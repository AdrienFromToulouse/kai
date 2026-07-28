'use client';

import { useEffect, useRef, useState } from 'react';

import type { IngestRun } from '@/lib/types';

const POLL_INTERVAL_MS = 2500;

/**
 * Owns the ingest run: starting one, polling it, and restoring the last one.
 *
 * The state lives here rather than in a component because the button and the
 * summary need it but must render on separate lines -- with both inside one flex
 * row, expanding the summary re-centred the header and made the title and button
 * jump.
 *
 * Ingest outlives a request, so the API returns a run id and this polls it.
 */
export function useIngestRun({ onComplete }: { onComplete: () => void }) {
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

  // Runs are stored, so a reload shows the last one rather than nothing --
  // otherwise the dropped-evidence count disappears while the facts it kept stay
  // on screen. A run still in flight resumes polling instead of being abandoned.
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

  return {
    run,
    error,
    starting,
    running: run?.status === 'queued' || run?.status === 'running',
    start,
  };
}
