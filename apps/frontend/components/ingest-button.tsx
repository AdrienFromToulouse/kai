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

      {run?.status === 'succeeded' && (
        <span className="text-xs text-[var(--color-muted)]">
          {run.stats.documents} documents · {run.stats.chunks} chunks ·{' '}
          {run.stats.facts_extracted} facts · {run.stats.flags} flags
          {run.stats.facts_rejected > 0 &&
            ` · ${run.stats.facts_rejected} rejected for unverifiable evidence`}
        </span>
      )}

      {error && <span className="text-xs text-[var(--color-blocked)]">{error}</span>}
    </div>
  );
}
