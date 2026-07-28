import type { UIMessageStreamWriter } from 'ai';

import { type Citation, parseAgentEvent } from './agent-events';
import { parseSse } from './sse';

export class AgentRunError extends Error {}

/**
 * Bridge the agent's SSE stream onto the AI SDK's UI message stream.
 *
 * Text arrives as deltas that must be bracketed by text-start/text-end, so the
 * first delta opens the block lazily and the end of the run closes it.
 * Citations become data parts, which is what lets the UI render a source chip
 * under the answer rather than burying provenance in the prose.
 */
export async function pipeAgentStream(
  body: ReadableStream<Uint8Array>,
  writer: UIMessageStreamWriter,
  options: { messageId?: string } = {},
): Promise<void> {
  const textId = options.messageId ?? 'answer';
  let textOpen = false;
  let citationIndex = 0;

  const openText = () => {
    if (!textOpen) {
      writer.write({ type: 'text-start', id: textId });
      textOpen = true;
    }
  };

  const closeText = () => {
    if (textOpen) {
      writer.write({ type: 'text-end', id: textId });
      textOpen = false;
    }
  };

  for await (const frame of parseSse(body)) {
    const event = parseAgentEvent(frame.data);
    if (!event) continue;

    switch (event.type) {
      case 'text_delta': {
        if (!event.text) break;
        openText();
        writer.write({ type: 'text-delta', id: textId, delta: event.text });
        break;
      }

      case 'tool_use': {
        writer.write({
          type: 'tool-input-available',
          toolCallId: event.tool_use_id,
          toolName: event.name,
          input: event.input ?? {},
        });
        break;
      }

      case 'tool_result': {
        writer.write({
          type: 'tool-output-available',
          toolCallId: event.tool_use_id,
          output: safeJson(event.content),
        });
        break;
      }

      case 'citations': {
        for (const item of event.items) {
          writer.write({
            type: 'data-citation',
            id: `citation-${citationIndex++}`,
            data: item satisfies Citation,
          });
        }
        break;
      }

      case 'error': {
        closeText();
        throw new AgentRunError(event.message);
      }

      case 'done': {
        closeText();
        return;
      }

      default:
        // Unknown event types are ignored so the agent can add new ones
        // without breaking an already-deployed frontend.
        break;
    }
  }

  // The stream ended without a done event (dropped connection, killed worker).
  closeText();
}

function safeJson(content: string): unknown {
  try {
    return JSON.parse(content);
  } catch {
    return content;
  }
}
