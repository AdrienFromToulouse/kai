'use client';

import { useCallback, useEffect, useState } from 'react';

import { productLabel, type Fact, type Flag, type FlagsResponse, type ProductsResponse } from '@/lib/types';
import { FlagBadge } from './flag-badge';
import { IngestButton } from './ingest-button';
import { IngestSummary } from './ingest-summary';
import { useIngestRun } from './use-ingest-run';

export function IntelligencePanel() {
  const [facts, setFacts] = useState<Fact[]>([]);
  const [flags, setFlags] = useState<Flag[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [productsResponse, flagsResponse] = await Promise.all([
        fetch('/api/products'),
        fetch('/api/flags'),
      ]);
      const products = (await productsResponse.json()) as ProductsResponse & { error?: string };
      const flagPayload = (await flagsResponse.json()) as FlagsResponse & { error?: string };

      if (!productsResponse.ok) throw new Error(products.error ?? 'could not load products');
      if (!flagsResponse.ok) throw new Error(flagPayload.error ?? 'could not load flags');

      setFacts(products.products.flatMap((entry) => entry.facts));
      setFlags(flagPayload.flags);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : String(cause));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { void load(); }, [load]);

  const ingest = useIngestRun({ onComplete: () => void load() });

  return (
    <section className="flex min-h-0 flex-col gap-4">
      <div className="flex flex-col overflow-hidden rounded-xl border border-[var(--color-line)] bg-[var(--color-surface)]">
        <header className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--color-line)] px-4 py-2.5">
          <h2 className="text-sm font-semibold">
            Intelligence table
            <span className="ml-2 font-normal text-[var(--color-muted)]">{facts.length} facts</span>
          </h2>
          <IngestButton running={ingest.running} starting={ingest.starting} onStart={() => void ingest.start()} />
        </header>

        {/* Its own row: inside the header, expanding the dropped-evidence list
            grew the flex row and items-center shifted the title and button. */}
        <IngestSummary run={ingest.run} error={ingest.error} />

        <div className="max-h-[26rem] overflow-auto">
          {error ? (
            <p className="px-4 py-6 text-sm text-[var(--color-blocked)]">{error}</p>
          ) : loading ? (
            <p className="px-4 py-6 text-sm text-[var(--color-muted)]">Loading…</p>
          ) : facts.length === 0 ? (
            <p className="px-4 py-6 text-sm text-[var(--color-muted)]">
              No facts yet. Run ingest to build the table from the source documents.
            </p>
          ) : (
            <FactTable facts={facts} />
          )}
        </div>
      </div>

      <FlagsReport flags={flags} loading={loading} />
    </section>
  );
}

function FactTable({ facts }: { facts: Fact[] }) {
  const [expanded, setExpanded] = useState<string | null>(null);

  return (
    <table className="w-full border-collapse text-sm">
      <thead className="sticky top-0 bg-[var(--color-canvas)] text-left text-xs uppercase tracking-wide text-[var(--color-muted)]">
        <tr>
          <th className="px-4 py-2 font-medium">Product</th>
          <th className="px-2 py-2 font-medium">Attribute</th>
          <th className="px-2 py-2 font-medium">Value</th>
          <th className="px-2 py-2 font-medium">Source</th>
          <th className="px-2 py-2 font-medium">Conf.</th>
          <th className="px-4 py-2 font-medium">Flag</th>
        </tr>
      </thead>
      <tbody>
        {facts.map((fact) => {
          // One document can state the same attribute more than once and mean
          // different things -- doc 01 lists a US price and "EU / UK price: not
          // published" as two `price` facts. This mirrors the row's DynamoDB key.
          const key = [
            fact.product,
            fact.attribute,
            fact.basis,
            fact.unit ?? "-",
            fact.source_file,
            fact.line_range,
          ].join("-");
          const open = expanded === key;
          return (
            <tr
              key={key}
              onClick={() => setExpanded(open ? null : key)}
              className="cursor-pointer border-t border-[var(--color-line)] align-top hover:bg-[var(--color-canvas)]"
            >
              <td className="px-4 py-2">{productLabel(fact.product)}</td>
              <td className="px-2 py-2 font-mono text-xs">{fact.attribute}</td>
              <td className="px-2 py-2">
                <span className="font-medium">
                  {fact.value}
                  {fact.unit ? ` ${fact.unit}` : ''}
                </span>
                {fact.basis && fact.basis !== 'unspecified' && (
                  <span className="ml-1 text-xs text-[var(--color-muted)]">
                    {fact.basis.replace(/_/g, ' ')}
                  </span>
                )}
                {open && (
                  <span className="mt-1.5 block whitespace-pre-wrap rounded border border-[var(--color-line)] bg-[var(--color-canvas)] p-2 font-mono text-[11px] leading-relaxed">
                    {fact.snippet}
                  </span>
                )}
              </td>
              {/* break-all, not break-words: a source filename is one long
                  unbreakable token, and overflow-wrap does not reduce a cell's
                  min-content width, so the table demanded 1081px inside an
                  836px column and pushed the whole page into a horizontal
                  scroll. word-break does shrink it. */}
              <td className="px-2 py-2 font-mono text-[11px] break-all min-w-[13rem] text-[var(--color-muted)]">
                {fact.source_file}
                {fact.line_range && `:${fact.line_range}`}
              </td>
              <td className="px-2 py-2 text-xs text-[var(--color-muted)]">
                {fact.confidence.toFixed(2)}
              </td>
              <td className="px-4 py-2">{fact.flag && <FlagBadge flag={fact.flag} />}</td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

function FlagsReport({ flags, loading }: { flags: Flag[]; loading: boolean }) {
  return (
    <div className="flex min-h-0 flex-col overflow-hidden rounded-xl border border-[var(--color-line)] bg-[var(--color-surface)]">
      <header className="border-b border-[var(--color-line)] px-4 py-2.5">
        <h2 className="text-sm font-semibold">
          Flags
          <span className="ml-2 font-normal text-[var(--color-muted)]">
            {flags.length} issue{flags.length === 1 ? '' : 's'}
          </span>
        </h2>
      </header>

      <div className="max-h-[22rem] divide-y divide-[var(--color-line)] overflow-auto">
        {loading ? (
          <p className="px-4 py-6 text-sm text-[var(--color-muted)]">Loading…</p>
        ) : flags.length === 0 ? (
          <p className="px-4 py-6 text-sm text-[var(--color-muted)]">
            Nothing flagged yet.
          </p>
        ) : (
          flags.map((flag, index) => (
            <article key={`${flag.product}-${flag.attribute}-${index}`} className="px-4 py-3">
              <div className="mb-1 flex flex-wrap items-center gap-2">
                <FlagBadge flag={flag.flag_type} />
                <span className="text-sm font-medium">
                  {flag.product ? productLabel(flag.product) : 'All products'}
                </span>
                <span className="font-mono text-xs text-[var(--color-muted)]">
                  {flag.attribute}
                </span>
              </div>

              <p className="mb-1.5 text-sm">{flag.summary}</p>

              {flag.register_citation && (
                <p className="mb-1.5 text-xs text-[var(--color-muted)]">
                  Register: “{flag.register_citation}”
                </p>
              )}

              <ul className="space-y-1">
                {flag.sources.map((source, sourceIndex) => (
                  <li key={`${source.source_file}-${sourceIndex}`} className="text-xs">
                    <span className="font-mono text-[var(--color-muted)]">
                      {source.source_file}
                      {source.line_range && `:${source.line_range}`}
                    </span>
                    <span className="ml-1.5 whitespace-pre-wrap font-mono text-[var(--color-ink)]">
                      {source.snippet}
                    </span>
                  </li>
                ))}
              </ul>
            </article>
          ))
        )}
      </div>
    </div>
  );
}
