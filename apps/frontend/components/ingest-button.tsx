'use client';

import { useEffect, useRef, useState } from 'react';

import type { IngestRun } from '@/lib/types';

const POLL_INTERVAL_MS = 2500;

/**
 * Ingest runs for longer than a request can wait, so the API hands back a run
 * id and this polls it.
 */
export function IngestButton({ onComplete }: { onComplete: () => void }) {
  const [run, setRun] = useState<IngestRun | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [starting, setStarting] = useState(false);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => () => { if (timer.current) clearTimeout(timer.current); }, []);

  // The run is stored, so a reload should show the last one rather than an
  // empty header -- otherwise "4 facts dropped" vanishes while the facts it
  // kept stay on screen. A run still in flight resumes polling instead of
  // being abandoned.
  useEffect(() => {
    let cancelled = false;
    void (async () => {
      try {
        const response = await fetch('/api/ingest');
        if (!response.ok) return;
        const latest = (await response.json()) as IngestRun | null;
        if (cancelled || !latest) return;
        setRun(latest);
        if (latest.status === 'failed') setError(latest.error ?? 'ingest failed');
        if (latest.status === 'queued' || latest.status === 'running') {
          timer.current = setTimeout(() => void poll(latest.run_id), POLL_INTERVAL_MS);
        }
      } catch {
        // A missing last run is not worth surfacing; the button still works.
      }
    })();
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const poll = async (runId: string) => {
    try {
      const response = await fetch(`/api/ingest/${runId}`);
      const payload = (await response.json()) as IngestRun & { error?: string };
      if (!response.ok) throw new Error(payload.error ?? `status ${response.status}`);

      setRun(payload);

      if (payload.status === 'succeeded') {
        onComplete();
        return;
      }
      if (payload.status === 'failed') {
        setError(payload.error ?? 'ingest failed');
        return;
      }
      timer.current = setTimeout(() => void poll(runId), POLL_INTERVAL_MS);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : String(cause));
    }
  };

  const start = async () => {
    setError(null);
    setStarting(true);
    try {
      const response = await fetch('/api/ingest', { method: 'POST' });
      const payload = (await response.json()) as { run_id?: string; error?: string };
      if (!response.ok || !payload.run_id) {
        throw new Error(payload.error ?? `status ${response.status}`);
      }
      setRun({ run_id: payload.run_id, status: 'queued' } as IngestRun);
      timer.current = setTimeout(() => void poll(payload.run_id!), POLL_INTERVAL_MS);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : String(cause));
    } finally {
      setStarting(false);
    }
  };

  const running = run?.status === 'queued' || run?.status === 'running';

  return (
    <div className="flex flex-wrap items-center gap-2">
      <button
        type="button"
        onClick={() => void start()}
        disabled={starting || running}
        className="rounded-md border border-[var(--color-line)] px-2.5 py-1 text-xs font-medium transition hover:border-[var(--color-accent)] hover:text-[var(--color-accent)] disabled:cursor-not-allowed disabled:opacity-50"
      >
        {running ? 'Ingesting…' : 'Run ingest'}
      </button>

      {running && run?.step && (
        <span className="text-xs text-[var(--color-muted)]">{run.step}</span>
      )}

      {run?.status === 'succeeded' && <RunSummary run={run} />}

      {error && <span className="text-xs text-[var(--color-blocked)]">{error}</span>}
    </div>
  );
}

const counts = (run: IngestRun) =>
  `${run.stats.documents} documents · ${run.stats.chunks} chunks · ` +
  `${run.stats.facts_extracted} facts · ${run.stats.flags} flags`;

/**
 * Reporting only a count would tell an analyst that evidence was discarded
 * without letting them judge whether it should have been, so the dropped rows
 * expand inline. A native <details> keeps it keyboard accessible for free.
 */
function RunSummary({ run }: { run: IngestRun }) {
  const dropped = run.stats.facts_rejected + run.stats.claims_rejected;
  const rejections = run.rejections ?? [];

  if (dropped === 0) {
    return <span className="text-xs text-[var(--color-muted)]">{counts(run)}</span>;
  }

  const parts = [
    run.stats.facts_rejected > 0 && `${run.stats.facts_rejected} facts`,
    run.stats.claims_rejected > 0 && `${run.stats.claims_rejected} claims`,
  ].filter(Boolean);

  return (
    <details className="text-xs text-[var(--color-muted)]">
      <summary className="cursor-pointer marker:text-[var(--color-line)] hover:text-[var(--color-ink)]">
        {counts(run)} · {parts.join(' and ')} dropped: evidence not verbatim
      </summary>

      <ul className="mt-2 max-h-64 space-y-2 overflow-y-auto rounded-md border border-[var(--color-line)] bg-[var(--color-surface)] p-3">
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
            <div className="text-[var(--color-muted)]">{rejection.reason}</div>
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
