import { createUIMessageStream, createUIMessageStreamResponse, type UIMessage } from 'ai';

import { pipeAgentStream } from '@/lib/agent-to-ui-stream';
import { agentInvocationUrl, isLocalAgent } from '@/lib/config';
import { signedFetch } from '@/lib/sigv4';

export const runtime = 'nodejs';
export const maxDuration = 300;

interface ChatRequest {
  messages?: UIMessage[];
  threadId?: string;
}

/** AgentCore requires a session id of at least 33 characters. */
function sessionIdFor(threadId: string): string {
  return `kai-session-${threadId}`.padEnd(33, '0');
}

function latestUserText(messages: UIMessage[]): string {
  for (let i = messages.length - 1; i >= 0; i--) {
    const message = messages[i];
    if (message.role !== 'user') continue;
    const text = message.parts
      .filter((part): part is { type: 'text'; text: string } => part.type === 'text')
      .map((part) => part.text)
      .join('');
    if (text.trim()) return text;
  }
  return '';
}

export async function POST(request: Request): Promise<Response> {
  const { messages = [], threadId = crypto.randomUUID() } =
    (await request.json()) as ChatRequest;

  const prompt = latestUserText(messages);
  if (!prompt) {
    return Response.json({ error: 'no user message to answer' }, { status: 400 });
  }

  // Conversation history lives in the agent, keyed by session: AgentCore
  // isolates sessions, so only the new turn goes over the wire.
  const body = JSON.stringify({ prompt });
  const headers = {
    'content-type': 'application/json',
    accept: 'text/event-stream',
    'x-amzn-bedrock-agentcore-runtime-session-id': sessionIdFor(threadId),
  };

  let upstream: Response;
  try {
    const url = agentInvocationUrl();
    upstream = isLocalAgent
      ? await fetch(url, { method: 'POST', headers, body })
      : await signedFetch({ service: 'bedrock-agentcore', method: 'POST', url, headers, body });
  } catch (error) {
    return Response.json({ error: describe(error) }, { status: 500 });
  }

  if (!upstream.ok || !upstream.body) {
    const detail = await upstream.text().catch(() => upstream.statusText);
    return Response.json(
      { error: `agent returned ${upstream.status}: ${detail}` },
      { status: 502 },
    );
  }

  const stream = createUIMessageStream({
    execute: ({ writer }) => pipeAgentStream(upstream.body!, writer),
    onError: describe,
  });

  return createUIMessageStreamResponse({ stream });
}

/**
 * Include the cause chain. undici reports every transport failure as the
 * useless "fetch failed" and puts the real reason -- DNS, TLS, a rejected
 * header, a timeout -- in `cause`.
 */
function describe(error: unknown): string {
  if (!(error instanceof Error)) return String(error);
  const parts = [error.message];
  let cause = error.cause;
  while (cause instanceof Error) {
    const code = (cause as { code?: string }).code;
    parts.push(`${cause.message}${code ? ` (${code})` : ''}`);
    cause = cause.cause;
  }
  return parts.join(' <- ');
}
