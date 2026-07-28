'use client';

/**
 * The control only. Progress, results and errors are reported by
 * `IngestSummary` on its own line, which keeps this header row a fixed height so
 * expanding the dropped-evidence list cannot shift the title or the button.
 */
export function IngestButton({
  running,
  starting,
  onStart,
}: {
  running: boolean;
  starting: boolean;
  onStart: () => void;
}) {
  return (
    <button
      type="button"
      onClick={onStart}
      disabled={starting || running}
      className="rounded-md border border-[var(--color-line)] px-2.5 py-1 text-xs font-medium transition hover:border-[var(--color-accent)] hover:text-[var(--color-accent)] disabled:cursor-not-allowed disabled:opacity-50"
    >
      {running ? 'Ingesting…' : 'Run ingest'}
    </button>
  );
}
