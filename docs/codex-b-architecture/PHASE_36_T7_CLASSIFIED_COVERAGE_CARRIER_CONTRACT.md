# Phase 36 T7 Classified Coverage Carrier Contract

Status: contract complete; implementation commits `b5ccfbf` and `566c2b8`
reviewed with no production defect; final PASS held for the protected Track 2
expectation update and the schema-boundary test correction

Owner: Codex B

Implementation owner: Codex C

Dependent design: `PHASE_36_T7_TRACK2_EVIDENCE_BINDING_DESIGN.md` REQUEST-1

## Decision

Add one nullable normalized field to the existing frozen evidence-section
model:

```text
SavedEvidenceSectionRead
  classified_coverage_percent: Decimal | None = None
```

The field is permitted only when `section_key` is
`before_after_portfolio_impact`. It carries the backend-computed
`ExposureImpactResult.classified_coverage.percent` value that already exists at
trade-impact construction time.

This is the smallest safe carrier. The percentage describes the completeness
of the same sector and industry exposure rows consumed by
`calc_exposure_delta`, so it belongs with the frozen before/after exposure
section. It does not belong in a parallel structure, a display label, a caveat
code, or a calculation-time reconstruction.

## Field Rules

`classified_coverage_percent`:

- is a finite decimal in the inclusive range zero through one hundred;
- is populated by `ExposureImpactResult.before_after_evidence_section()` from
  `self.classified_coverage.percent` for newly constructed available sections;
- is `None` for unavailable sections;
- is `None` when absent from a historical artifact;
- is forbidden on every section key other than
  `before_after_portfolio_impact`; and
- is never parsed, inferred, or recovered from `summary_label`,
  `detail_labels`, caveat text, account state, provider data, or report prose.

Historical artifacts are not migrated, backfilled, recomputed, refetched, or
recomposed. Their missing field validates as `None` and preserves existing
readback behavior.

The field is an aggregate percentage already represented in existing
human-readable coverage prose. It carries no position rows, holdings, account
identifier, provider identifier, raw source value, or new private-data class.

## Calculation Projection

For an otherwise available `calc_exposure_delta` result, the calculation adds:

```text
fact_key: classified_coverage_percent
value_label: the frozen normalized percentage
unit_label: percent
```

The calculation reads only
`evidence.before_after_portfolio_impact.classified_coverage_percent`.

If the carrier is `None`, including for a historical artifact, the calculation
omits this fact key and preserves its existing availability and existing
before/after exposure values. It must not parse a display label to manufacture
the key. Track 2 may bind the key only when it is genuinely present; absence
degrades through the existing missing-key path.

## REQUEST-3 Independence

REQUEST-3 does not depend on this schema carrier and proceeds independently as
an isolated calculation change.

For every available `calc_financial_ratios` result, add:

```text
fact_key: computed_ratio_count
value_label: count of successfully computed ratio facts
unit_label: count
```

The count is computed before the count row itself is appended. The existing
zero-computable-ratio path remains unavailable and does not emit a misleading
zero count. No schema or frozen-evidence change is required for REQUEST-3.

## Authorized Files

REQUEST-1 implementation is limited to:

- `backend/app/schemas/reports.py`;
- `backend/app/services/trade_review/exposure_engine.py`;
- `backend/app/services/agent_team/tools/calculations.py`; and
- focused schema, exposure-engine, calculation, and readback tests.

REQUEST-3 is limited to `calculations.py` and its focused tests. It should be a
separate commit from REQUEST-1 so the schema-bearing change remains auditable.

No Track 2 orchestration file, prompt, gate, safety module, current-quote path,
frontend, source client, provider client, route, persistence table, or live-call
behavior is authorized.

## Required Verification

1. A newly constructed available before/after section freezes the exact
   deterministic classified-coverage percentage.
2. An unavailable before/after section carries `None`.
3. A historical payload without the field validates and reads back with
   `None`, with no recomputation, source call, provider call, or backfill.
4. Values below zero, above one hundred, or non-finite values fail schema
   validation.
5. A non-null carrier on any other section key fails schema validation.
6. A non-null carrier on an unavailable before/after section fails schema
   validation.
7. `calc_exposure_delta` emits the exact frozen value once and retains all
   existing output facts and ordering.
8. With a missing historical carrier, `calc_exposure_delta` omits the new key
   while preserving its existing available/unavailable result.
9. A misleading coverage sentence in `detail_labels` cannot affect the emitted
   value; a test must prove there is no display-text parse fallback.
10. Serialization and readback retain no additional private/raw/provider
    fields.
11. REQUEST-3 emits `computed_ratio_count` equal to the number of computed
    ratio facts on every available result, including partial-ratio fixtures.
12. REQUEST-3 preserves the existing unavailable result when no ratio can be
    computed.
13. Focused schema, exposure, calculation, and saved-readback suites pass, then
    the full offline backend suite and `git diff --check` pass.

## Sequencing

Codex C implements and commits REQUEST-3 first as the independent calculation
slice. Codex C then implements REQUEST-1 against this carrier contract as a
separate schema-bearing slice and returns both for Codex B review. The normalized
event carrier remains queued behind both changes, matching Claude G's recorded
sequence.
