import type { FlagType } from '@/lib/types';

const STYLES: Record<FlagType, { symbol: string; label: string; className: string }> = {
  conflict: {
    symbol: '⚠',
    label: 'Sources disagree',
    className: 'border-amber-300 bg-amber-50 text-[var(--color-conflict)]',
  },
  non_compliant_claim: {
    symbol: '⛔',
    label: 'Not permitted in the EU/UK',
    className: 'border-red-300 bg-red-50 text-[var(--color-blocked)]',
  },
  missing: {
    symbol: '∅',
    label: 'No source states a value',
    className: 'border-slate-300 bg-slate-100 text-[var(--color-gap)]',
  },
};

const TEXT: Record<FlagType, string> = {
  conflict: 'conflict',
  non_compliant_claim: 'non-compliant',
  missing: 'missing',
};

export function FlagBadge({ flag, withText = true }: { flag: FlagType; withText?: boolean }) {
  const style = STYLES[flag];
  if (!style) return null;

  return (
    <span
      title={style.label}
      className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-xs font-medium ${style.className}`}
    >
      <span aria-hidden>{style.symbol}</span>
      {withText && TEXT[flag]}
      <span className="sr-only">{style.label}</span>
    </span>
  );
}
