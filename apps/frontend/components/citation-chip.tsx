'use client';

import { useState } from 'react';

import type { Citation } from '@/lib/agent-events';

/**
 * A source chip under an answer. Clicking reveals the snippet verbatim — the
 * point is that a reader can check the claim against the source text without
 * leaving the page.
 */
export function CitationChip({ citation }: { citation: Citation }) {
  const [open, setOpen] = useState(false);

  return (
    <span className="relative inline-block">
      <button
        type="button"
        onClick={() => setOpen((value) => !value)}
        aria-expanded={open}
        className="rounded-full border border-[var(--color-line)] bg-white px-2 py-0.5 font-mono text-[11px] text-[var(--color-muted)] transition hover:border-[var(--color-accent)] hover:text-[var(--color-accent)]"
      >
        {citation.source_file}
        {citation.line_range && `:${citation.line_range}`}
      </button>

      {open && (
        <span className="absolute bottom-full left-0 z-20 mb-1 block w-[min(34rem,80vw)] rounded-lg border border-[var(--color-line)] bg-white p-3 shadow-lg">
          <span className="mb-1 block font-mono text-[11px] text-[var(--color-muted)]">
            {citation.source_file}
            {citation.line_range && ` · lines ${citation.line_range}`}
          </span>
          <span className="block whitespace-pre-wrap font-mono text-xs leading-relaxed text-[var(--color-ink)]">
            {citation.snippet}
          </span>
        </span>
      )}
    </span>
  );
}
