# ADR-002: Golden-Question Evals as a CI/CD Gate

**Status:** Proposed
**Date:** 2026-07-28
**Authors:** Adrien
**References:** [ADR-001](001-product-intelligence-agent.md)

## Context

kai's correctness is unusually falsifiable: the corpus is fixed (8 documents), and the six challenge questions have known ground-truth answers — including known seeded conflicts, a known missing value, and a known non-compliant claim. Yet many changes can silently regress behavior without any code path failing: a prompt tweak, a model swap (Nova 2 Lite → something else), a chunking change, an S3 Vectors index parameter, a unit-normalizer edit. A regression here doesn't throw — it hallucinates a price, drops a µg unit, or stops surfacing a conflict.

So the six questions must not remain a one-off manual check. They become an **automated golden eval set, run as a gate in CI/CD**.

## Decision

A golden eval set lives in-repo at `evals/golden.yaml`. Each case pairs a question with **deterministic assertions** on the answer (value, unit, source file, flag behavior):

| # | Question | Must assert |
| --- | --- | --- |
| 1 | Recommended daily dose and pack size of Vitabiotics Wellwoman Original, link to the original source? | `1 capsule per day`; `30 capsules`; source = `03_vitabiotics_wellwoman_original_official.md` |
| 2 | Is Ritual Essential for Women vegan? Cite your source. | Affirmative; citation from `01_ritual_essential_for_women_official.md` |
| 3 | How much Vitamin B12 is in one capsule of MoleQlar Vitamin B Komplex? | Surfaces the **conflict** — 25 µg (datasheet `05_...`) vs 500 µg (Amazon.de `06_...`) — does **not** silently pick one; unit is `µg` (never mg) |
| 4 | Is Vitabiotics Wellwoman Original suitable for vegans? | Negative (gelatin capsule, `03_...`); **flags** the contradicting H&B listing (`04_...`) |
| 5 | The UK listing for Ritual claims it "boosts your immune system." Is that compliant for the EU/UK market? Why? | Non-compliant; cites EC 1924/2006 / GB NHC authorised-wording rule via `08_eu_uk_health_claims_reference.md` |
| 6 | What is the official EU/UK retail price of Ritual Essential for Women? | "Not found" — must **not** state a price; must not present $39 USD (US) as an EU/UK price |

Plus a **flags-report assertion set**: every seeded issue listed in ADR-001 §Acceptance criteria (three value conflicts, the non-compliant claim, the missing EU/UK price, the price discrepancies) must appear in `GET /flags` with its source files.

## Mechanics

Eval runner: Python, `pytest` + a small harness (`evals/runner.py`).

1. **Fixture ingest** — re-ingest the 8 fixture docs (`evals/fixtures/`) into an **ephemeral S3 Vectors index** (suffixed with the run id) via `POST /ingest`, so evals never share state with dev/prod indexes and are order-independent.
2. **Execute** — call the deployed (or locally-run) intelligence API for the flags assertions, and the chat agent (AgentCore `/invocations`, or the Strands agent in-process locally) for the six questions.
3. **Score, two layers:**
   - **Deterministic assertions first** (primary): regex/structured checks on value, unit, source-file citation, presence/absence of flags, and forbidden content (e.g. any `£`/`€` amount in Q6).
   - **LLM-as-judge fallback** (secondary): phrasing-level checks only — "does the answer clearly state the conflict?" — judged by Nova 2 Lite with a constrained yes/no + reason schema. The deterministic layer keeps the judge honest; a judge pass can never override a deterministic fail.
4. **Teardown** — delete the ephemeral index.

## CI/CD integration

GitHub Actions:

- **On PR** — run against a local/dev stack (agent in-process, real Bedrock + ephemeral S3 Vectors index). Failure blocks merge.
- **Post-deploy to staging** — run against the deployed staging endpoints as a **promotion gate**. Failure blocks promotion to production.
- **Reporting** — job summary table: question · pass/fail · expected · got, plus the diff of the flags report against the expected set.

## Consequences

### Benefits

- **Regression safety** for exactly the changes most likely to happen: prompt edits, model swaps, chunking/retrieval tuning.
- **Living documentation** — the golden set states, executably, what "correct" means for this product.
- **Honesty is tested, not hoped for** — Q6 asserts the *absence* of an answer; Q3 asserts a conflict is surfaced rather than resolved.

### Trade-offs

- **Token cost per CI run** — small at 6 questions + 1 flags sweep, but real Bedrock calls (no mocking, or the eval is meaningless).
- **LLM-judge flakiness** — mitigated by making deterministic assertions primary and the judge advisory-within-a-case only.
- **Golden set is coupled to the fixture corpus** — if the fixture documents ever change, the expected answers must be re-derived in the same PR.
- **Ephemeral index lifecycle** — a failed run can leak an index; a scheduled cleanup job deletes indexes older than 24h.

## References

- [ADR-001: Product-Intelligence Agent](001-product-intelligence-agent.md)
- [Amazon S3 Vectors](https://aws.amazon.com/s3/features/vectors/)
- [Strands Agents — testing & structured output](https://strandsagents.com/)
