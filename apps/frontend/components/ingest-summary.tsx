'use client';

import type { IngestRun } from '@/lib/types';

/**
 * What the last ingest produced, on its own line beneath the header.
 *
 * It is labelled and dated because it is usually a *past* run restored on load,
 * not what just happened -- and because extraction is not reproducible, so the
 * same corpus has yielded 54 facts on one run and 35 on the next. Undated counts
 * invite the reader to treat them as the current truth.
 */
export function IngestSummary({ run, error }: { run: IngestRun | null; error: string | null }) {
  if (!run && !error) return null;

  return (
    <div className="border-b border-[var(--color-line)] px-4 py-2 text-xs text-[var(--color-muted)]">
      {error ? (
        <span className="text-[var(--color-blocked)]">{error}</span>
      ) : run?.status === 'queued' || run?.status === 'running' ? (
        <span>Ingesting{run.step ? ` · ${run.step}` : '…'}</span>
      ) : run?.status === 'succeeded' ? (
        <SucceededRun run={run} />
      ) : null}
    </div>
  );
}

function when(run: IngestRun): { label: string; iso: string } | null {
  const iso = run.finished_at ?? run.started_at;
  if (!iso) return null;
  const at = new Date(iso);
  if (Number.isNaN(at.getTime())) return null;
  return {
    // Rendered only after the run arrives from a client fetch, so there is no
    // server-rendered markup for a locale difference to disagree with.
    label: at.toLocaleString(undefined, {
      day: 'numeric',
      month: 'short',
      hour: '2-digit',
      minute: '2-digit',
    }),
    iso,
  };
}

const counts = (run: IngestRun) =>
  `${run.stats.documents} documents · ${run.stats.chunks} chunks · ` +
  `${run.stats.facts_extracted} facts · ${run.stats.flags} flags`;

function SucceededRun({ run }: { run: IngestRun }) {
  const at = when(run);
  const label = (
    <>
      <span className="font-medium text-[var(--color-ink)]">Latest ingest</span>
      {at && (
        <>
          {' '}
          <time dateTime={at.iso} title={at.iso}>
            {at.label}
          </time>
        </>
      )}
      {' · '}
      {counts(run)}
    </>
  );

  const dropped = run.stats.facts_rejected + run.stats.claims_rejected;
  if (dropped === 0) return <span>{label}</span>;

  const parts = [
    run.stats.facts_rejected > 0 && `${run.stats.facts_rejected} facts`,
    run.stats.claims_rejected > 0 && `${run.stats.claims_rejected} claims`,
  ].filter(Boolean);

  return (
    <details>
      <summary className="cursor-pointer marker:text-[var(--color-line)] hover:text-[var(--color-ink)]">
        {label} · {parts.join(' and ')} dropped: evidence not verbatim
      </summary>

      {/* Reporting only a count would tell an analyst that evidence was
          discarded without letting them judge whether it should have been. */}
      <ul className="mt-2 max-h-64 space-y-2 overflow-y-auto rounded-md border border-[var(--color-line)] bg-[var(--color-canvas)] p-3">
        {(run.rejections ?? []).map((rejection, index) => (
          <li key={`${rejection.source_file}-${index}`} className="space-y-0.5">
            <div className="text-[var(--color-ink)]">
              <span className="font-medium">{rejection.source_file}</span>
              <span className="text-[var(--color-muted)]">
                {' '}
                · {rejection.kind}
                {rejection.attribute || rejection.claim_text
                  ? ` · ${rejection.attribute ?? rejection.claim_text}`
                  : ''}
              </span>
            </div>
            <div>{rejection.reason}</div>
            {rejection.snippet && (
              <div className="font-mono text-[11px] break-words text-[var(--color-conflict)]">
                claimed: “{rejection.snippet}”
              </div>
            )}
          </li>
        ))}
      </ul>
    </details>
  );
}
