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
  // A document yielding nothing is the failure worth naming first: dropped-row
  // counts read the same whether one attribute was lost or a whole source was.
  const lost = run.stats.documents_without_facts ?? [];
  if (dropped === 0 && lost.length === 0) return <span>{label}</span>;

  const parts = [
    run.stats.facts_rejected > 0 && `${run.stats.facts_rejected} facts`,
    run.stats.claims_rejected > 0 && `${run.stats.claims_rejected} claims`,
  ].filter(Boolean);

  // A row is usually dropped for quoting the source inexactly, but not always:
  // a document whose extraction returned nothing at all is also reported here,
  // and calling that "not verbatim" hides that a whole document was lost. The
  // per-row reasons below are specific, so the headline only generalises when
  // every row agrees.
  const rejections = run.rejections ?? [];
  const allVerbatim =
    rejections.length > 0 && rejections.every((rejection) => rejection.reason.includes('verbatim'));

  return (
    <details>
      <summary className="cursor-pointer marker:text-[var(--color-line)] hover:text-[var(--color-ink)]">
        {label}
        {parts.length > 0 && (
          <>
            {' · '}
            {parts.join(' and ')} dropped{allVerbatim ? ': evidence not verbatim' : ''}
          </>
        )}
        {lost.length > 0 && (
          <span className="text-[var(--color-conflict)]">
            {' · '}
            {lost.length === 1 ? '1 document yielded' : `${lost.length} documents yielded`} no facts
          </span>
        )}
      </summary>

      {lost.length > 0 && (
        <ul className="mt-2 space-y-0.5 text-[var(--color-conflict)]">
          {lost.map((source_file) => (
            <li key={source_file}>
              <span className="font-medium">{source_file}</span> contributed no facts
            </li>
          ))}
        </ul>
      )}

      {/* Reporting only a count would tell an analyst that evidence was
          discarded without letting them judge whether it should have been. */}
      {rejections.length > 0 && (
        <ul className="mt-2 max-h-64 space-y-2 overflow-y-auto rounded-md border border-[var(--color-line)] bg-[var(--color-canvas)] p-3">
          {rejections.map((rejection, index) => (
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
      )}
    </details>
  );
}
