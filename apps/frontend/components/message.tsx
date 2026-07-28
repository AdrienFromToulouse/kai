'use client';

import type { UIMessage } from 'ai';
import Markdown from 'react-markdown';
import remarkGfm from 'remark-gfm';

import type { Citation } from '@/lib/agent-events';
import { CitationChip } from './citation-chip';

const TOOL_LABELS: Record<string, string> = {
  search_knowledge_base: 'Searching the source documents',
  get_product_facts: 'Reading the intelligence table',
  get_flags: 'Checking known issues',
  check_claim_compliance: 'Checking the EU/UK claims register',
};

type MessagePart = UIMessage['parts'][number];

interface ToolPartFields {
  state?: string;
  toolCallId?: string;
}

function isToolPart(part: MessagePart): boolean {
  return part.type.startsWith('tool-') || part.type === 'dynamic-tool';
}

export function Message({ message }: { message: UIMessage }) {
  const isUser = message.role === 'user';

  const text = message.parts
    .filter((part): part is { type: 'text'; text: string } => part.type === 'text')
    .map((part) => part.text)
    .join('');

  const citations = message.parts
    .filter((part): part is { type: 'data-citation'; data: Citation } =>
      part.type === 'data-citation',
    )
    .map((part) => part.data);

  const tools = message.parts.filter(isToolPart);

  if (isUser) {
    return (
      <div className="flex justify-end">
        <div className="max-w-[85%] rounded-2xl rounded-br-sm bg-[var(--color-accent)] px-3.5 py-2 text-sm text-white">
          {text}
        </div>
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-2">
      {tools.length > 0 && (
        <div className="flex flex-wrap gap-1.5">
          {tools.map((part, index) => (
            <ToolChip key={(part as ToolPartFields).toolCallId ?? index} part={part} />
          ))}
        </div>
      )}

      {text && (
        <div className="prose-answer max-w-none rounded-2xl rounded-bl-sm border border-[var(--color-line)] bg-white px-3.5 py-2.5 text-sm leading-relaxed">
          <Markdown remarkPlugins={[remarkGfm]}>{text}</Markdown>
        </div>
      )}

      {citations.length > 0 && (
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="text-[11px] uppercase tracking-wide text-[var(--color-muted)]">
            Sources
          </span>
          {citations.map((citation, index) => (
            <CitationChip key={`${citation.source_file}-${citation.line_range}-${index}`} citation={citation} />
          ))}
        </div>
      )}
    </div>
  );
}

function ToolChip({ part }: { part: MessagePart }) {
  // Part types are `tool-<name>` for typed tools and `dynamic-tool` otherwise.
  const fields = part as ToolPartFields & { toolName?: string };
  const toolName = part.type === 'dynamic-tool' ? (fields.toolName ?? '') : part.type.slice('tool-'.length);
  const label = TOOL_LABELS[toolName] ?? toolName;
  const finished = fields.state === 'output-available' || fields.state === 'output-error';

  return (
    <span className="inline-flex items-center gap-1.5 rounded-full border border-[var(--color-line)] bg-white px-2 py-0.5 text-[11px] text-[var(--color-muted)]">
      <span aria-hidden>{finished ? '✓' : '…'}</span>
      {label}
    </span>
  );
}
