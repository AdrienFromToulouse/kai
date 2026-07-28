/** Shapes returned by the intelligence API. Mirrors kai_core.models. */

export type FlagType = 'conflict' | 'missing' | 'non_compliant_claim';

export interface Fact {
  product: string;
  attribute: string;
  value: string;
  unit?: string | null;
  basis?: string;
  source_file: string;
  doc_type?: string | null;
  snippet: string;
  line_range: string;
  confidence: number;
  flag?: FlagType | null;
  run_id?: string | null;
}

export interface FlagSource {
  source_file: string;
  value?: string | null;
  unit?: string | null;
  basis?: string | null;
  snippet: string;
  line_range: string;
}

export interface Flag {
  flag_type: FlagType;
  product?: string | null;
  attribute: string;
  summary: string;
  sources: FlagSource[];
  register_citation?: string | null;
  run_id?: string | null;
}

export interface ProductFacts {
  product: string;
  facts: Fact[];
}

export interface ProductsResponse {
  products: ProductFacts[];
  count: number;
}

export interface FlagsResponse {
  flags: Flag[];
  count: number;
  by_type: Record<string, number>;
}

/** A row the verbatim gate discarded. `snippet` is what the model claimed to be
 *  quoting — text that is not in the document, which is why it was cut. */
export interface Rejection {
  kind: 'fact' | 'claim';
  reason: string;
  source_file: string;
  snippet?: string;
  product?: string | null;
  attribute?: string | null;
  value?: string | null;
  claim_text?: string | null;
}

export interface IngestRun {
  run_id: string;
  status: 'queued' | 'running' | 'succeeded' | 'failed';
  step?: string | null;
  started_at?: string | null;
  finished_at?: string | null;
  error?: string | null;
  stats: {
    documents: number;
    chunks: number;
    vectors: number;
    facts_extracted: number;
    facts_rejected: number;
    claims_rejected: number;
    flags: number;
    /** Documents that produced no fact at all — the pipeline lost them. */
    documents_without_facts?: string[];
  };
  rejections?: Rejection[];
}

export const PRODUCT_LABELS: Record<string, string> = {
  'ritual-essential-for-women': 'Ritual Essential for Women',
  'wellwoman-original': 'Vitabiotics Wellwoman Original',
  'moleqlar-vitamin-b-komplex': 'MoleQlar Vitamin B Komplex',
};

export function productLabel(slug: string): string {
  return PRODUCT_LABELS[slug] ?? slug;
}
