# Phase 36 T7 Normalized Event Carrier Contract

Status: PASS; Claude G approved the additive economic bridge, with the existing
top-level evidence field explicitly defined as a derived consumer projection of
the authoritative nested frozen section

Owner: Codex B

Implementation owner after review: Codex C

Dependent design: `PHASE_36_T7_TRACK3A_FACT_SLOT_IDENTITY_DESIGN.md`

## Decision

Newly frozen evidence sections that carry event instances must retain a small,
typed normalized event carrier. The carrier gives the backend an identity for
one event inside one saved artifact without retaining or exposing a provider
identifier.

The carrier is required before Track 3a can make `calc_event_window` facts
addressable. Until it exists, event-backed required functions continue to fail
closed. They must not claim that event evidence was absent merely because the
existing flattened facts cannot identify an event instance.

## Current Defect

Event evidence is currently flattened in two incompatible ways:

- `public_events_calendar` stores repeated `form_type`, `filing_date`, and
  `filing_reference` facts without a shared event-instance key.
- `economic_awareness_snapshot` stores event metadata in `detail_labels`.

`calc_event_window` scans those fields for dates and then emits repeated
`event_date` and `event_name` rows. Two events on the same date can therefore
produce identical `(fact_key, value_label)` pairs. Existing pair-based dedup can
drop one, while first-match rendering can point at the wrong instance.

Date, label, sequence position, and a composite of display fields are not event
identities. Provider references are not acceptable replacements because they
may expose raw source structure or correlate the same event across a user's
saved reviews.

## Additive Frozen Shape

Add one frozen model with `extra="forbid"`:

```text
SavedNormalizedEventCarrierRead
  carrier_ref: str
  event_date: date
  event_label: str | None
```

Add this field to both event-capable section models:

```text
normalized_events: tuple[SavedNormalizedEventCarrierRead, ...] = ()
```

The field belongs on:

- `SavedPublicEvidenceSectionRead`, used by `public_events_calendar`; and
- `SavedEvidenceSectionRead`, used by `economic_awareness_snapshot`.

Section placement supplies source and evidence-lane identity. The carrier does
not duplicate source keys, rights state, freshness, or attribution.

## Economic Awareness Frozen Bridge

The economic-calendar cache is not itself a saved-review artifact boundary.
`EconomicCalendarSnapshot` remains an in-memory or local-cache normalized
source object and `read_from_snapshot()` remains an API projection. Neither is
treated as frozen report evidence.

The smallest additive bridge uses the existing public-evidence freeze:

```text
SavedPublicEvidencePackageRead
  economic_awareness_snapshot: SavedEvidenceSectionRead | None = None
```

The field is optional and defaults to `None`, so historical
`p29b_public_v1` packages validate without migration. The public-evidence schema
version is not bumped. This field is the sole frozen-artifact location for the
economic-awareness section; no field is added to
`SavedDeterministicReviewSummaryRead`, `SavedReviewArtifactRead`, a database
model, or a new persistence object.

`SavedEvidencePackageRead.from_saved_review_artifact()` projects the nested
section to its existing top-level `economic_awareness_snapshot` read field. If
the artifact has no public evidence, the optional field is `None`, or the
section is unavailable, it preserves the existing backend-owned `not_reviewed`
section. It never consults the active calendar store, cache, provider, current
time, or display labels during readback.

This projection replaces the current unconditional not-reviewed constructor.
The authoritative frozen location remains
`artifact.public_evidence.economic_awareness_snapshot`; the top-level
`SavedEvidencePackageRead.economic_awareness_snapshot` is a derived alias for
existing tool compatibility, not a second frozen copy. When the nested section
is present and available or limited, the projected field is that exact validated
section. Otherwise the existing backend-owned not-reviewed placeholder is used.

Existing consumers remain single-path: `_tool_economic_awareness_context()`,
`calc_event_window`, freshness inventory, and evidence-gap inspection continue
to resolve the top-level `SavedEvidencePackageRead` field. They must not reach
back into `artifact.public_evidence` independently. Consequently
`calc_event_window` sees the populated frozen section through projection rather
than the former hardcoded placeholder, with no calculation-time source lookup
or duplicate resolver.

The public-evidence preparation route resolves the active normalized
`EconomicCalendarSnapshot` exactly once and passes that object explicitly into
`prepare_public_evidence_for_thread()`. The preparation service must not perform
an ambient global-store lookup. `get_active_economic_calendar_snapshot()` may
restore the existing normalized local cache, but it must not trigger an HTTP
refresh or provider call. Tests inject the snapshot directly.

At preparation/freeze time, a pure normalization adapter converts only an
approved FRED snapshot into `SavedEvidenceSectionRead`:

- `snapshot.source_label` and every retained record's `source_label` must equal
  the backend-owned `FRED_SOURCE_LABEL`;
- only normalized US macro records within the snapshot's frozen window are
  retained;
- each retained record contributes only a safe event/release label and a
  strictly normalized event date to `detail_labels` and `normalized_events`;
- actual, forecast, previous, unit, importance, currency, country, time,
  provider reference, and raw payload fields are not copied;
- the section key is exactly `economic_awareness_snapshot` and the closed
  approval caveat is `fred_economic_awareness_approved`; and
- an absent, non-FRED, empty, malformed, or unsafe snapshot produces `None`,
  preserving the existing not-reviewed projection rather than manufacturing
  availability.

Excluding actual, forecast, and previous values is a **scope and provenance
separation**, not an advice-boundary judgment that figures are inherently
unsafe. `economic_awareness_snapshot` is the release/event-metadata lane.
Third-party forecast semantics and redistribution rights are not uniform, and
FRED observation values already belong to the separately normalized
`fred_macro_series_snapshot` lane, where source, date, unit, rights, and
comparison semantics are explicit. The event carrier therefore identifies what
event occurred and when; it does not duplicate or relabel observation values.
The advice gate remains unchanged. News may consume reviewed macro figures from
the macro-series calculation path, but it may not obtain them from event
metadata.

The adapter mints new artifact-local carrier refs each time the same normalized
snapshot is frozen into a different artifact. Once `artifact.public_evidence`
exists, preparation remains idempotent and returns the frozen package without
reminting.

Both event sections now live once in the same frozen
`SavedPublicEvidencePackageRead`: SEC in `public_events_calendar` and FRED in
`economic_awareness_snapshot`. Its validator enforces carrier-ref uniqueness
across both sections. The derived `SavedEvidencePackageRead` projection may
expose the economic section through its existing top-level field for tool
compatibility, but it does not create, copy into a second frozen location, or
revalidate the projected duplicate as a second event.

### Field Rules

`carrier_ref`:

- has the exact grammar `evcar_[a-f0-9]{32}`;
- is generated with at least 128 bits of cryptographic randomness during the
  per-artifact normalization/freeze operation;
- is unique across all normalized event carriers in one frozen evidence
  package;
- is different when the same external event is normalized into a different
  saved artifact;
- is never derived from event position, date, time, label, form type, accession
  number, URL, path, provider key, or a composite of those values; and
- is never copied from the existing economic-calendar `event_reference` or any
  external identifier.

`event_date` is a strictly normalized calendar date obtained from the reviewed
source field for that event. It is not parsed from report prose or a display
label at calculation time.

`event_label` is optional normalized display text already approved for the
section, such as a form type or economic-release name. It must pass the existing
public/saved-evidence text safety rules. It must contain no URL, path, accession
number, opaque external identifier, provider-internal key, or raw payload
fragment. An unavailable safe label remains `None`; identity does not depend on
the label.

## Artifact Scope

Carrier creation occurs once in the per-artifact normalization/freeze path,
after source rows have been normalized and before the saved evidence package is
sealed. A reusable provider cache may retain normalized event content, but it
must not retain a minted `carrier_ref` for reuse by another artifact. If cached
content is used, the freeze path creates an artifact-local copy and mints new
references.

Within one artifact, freeze and readback preserve the carrier byte-for-byte.
No read path regenerates, replaces, hashes, resequences, or re-normalizes it.

Two same-date events receive distinct references. A repeated source row is not
deduplicated by date or label at this boundary; any reviewed source-level dedup
must happen before carrier creation using source semantics, not carrier values.

### Why Deliberate Instability Is Correct

`carrier_ref` is deliberately unstable across artifacts. The identity must be
stable only after one artifact freezes so calculations and readback can refer to
the same event instance inside that artifact. Making it stable for the same
external event across artifacts would create a correlatable identifier: two
saved reviews could be compared to learn that they contain the same event.

This is why a random reference is the contract, not a temporary implementation
shortcut. Replacing it with a source ID, deterministic hash, global counter,
timestamp, date/label composite, or reproducible UUID is a privacy regression,
even if the replacement looks more convenient or "stable." Source-layer
ownership means the normalization boundary mints and attaches the carrier; it
does not mean the external event must receive a durable cross-artifact identity.

## Source And Normalization Ownership

Identity originates in the source/normalization layer. The calculation layer
may consume and copy the frozen carrier into an internal event grouping, but it
must never invent an event identity from position, date, label, or a composite.

For the current sources:

- each retained SEC recent-filing row produces one carrier using the normalized
  filing date and safe form-type label; raw accession/path/file values and the
  current positional `filref_recent_*` display reference never populate
  `carrier_ref`;
- each retained FRED/economic-calendar row produces one carrier using its
  normalized event date and safe event title; the existing
  `EconomicCalendarEventRecord.event_reference` never populates
  `carrier_ref`.

The existing flattened facts and labels may remain for historical presentation
compatibility in this slice. Track 3a must consume `normalized_events` for
instance identity and must not reconstruct identity from those legacy fields.

## Model And Reader Boundary

The carrier is backend-internal frozen metadata:

- it is not included in analyst or PM prompt payloads;
- it is not a model-selectable evidence reference;
- it is not rendered in report markdown, Reports reader projections, exports,
  warnings, diagnostics, logs, or UI copy;
- it is not returned by calculation display rows; and
- it is not used as a source citation or attribution label.

Track 3a may project a separately reviewed opaque fact slot to the model. It
must not expose `carrier_ref` verbatim. Any mapping from carrier to model-facing
slot is owned by the Track 3a contract and must prove that the carrier cannot be
recovered from the prompt payload.

## Compatibility And Failure Behavior

This is additive:

- historical frozen sections validate with `normalized_events=()`;
- historical artifact bytes are not rewritten, migrated, or backfilled;
- no readback recomposition or source refetch occurs;
- the outer `p36_tool_run_freeze_v1` marker is unchanged; and
- no calculation-envelope or prompt version changes in this carrier slice.

For new Track 3a generation, an event-capable section with legacy event facts
but no normalized carrier is an identity-contract incompatibility. Event-backed
functions fail closed with a backend-owned closed code before the model is
called. They do not emit gap prose and do not synthesize a carrier.

Malformed, duplicate, unsafe, or cross-section-reused carrier references reject
the new frozen package before generation. They do not degrade to positional
matching.

Validation and rejection errors use closed, static messages or codes. They must
never interpolate, serialize, log, or otherwise echo the rejected `carrier_ref`
or any carrier field value. This applies to schema errors, package validation,
normalization failures, duplicate detection, diagnostics, warnings, logs, API
errors, and test snapshots.

## Required Verification

Codex C's implementation must use synthetic fixtures to prove:

1. two events with the same date and label retain two distinct carrier refs;
2. the same normalized event frozen into two artifacts receives different refs;
3. freeze/readback of one artifact preserves every ref byte-for-byte with zero
   source, provider, calculation, or generation reruns;
4. historical sections without `normalized_events` validate and are not
   backfilled or reserialized;
5. duplicate refs anywhere in one evidence package fail closed;
6. malformed refs fail exact-shape validation;
7. raw URLs, paths, accession numbers, provider keys, and secret-like values are
   rejected from carrier fields and serialized payloads;
8. SEC carrier creation does not copy `filing_reference`, accession data, path,
   file name, or positional index into `carrier_ref`;
9. FRED/economic carrier creation does not copy or transform the existing
   `event_reference` into `carrier_ref`;
10. a reusable provider/cache result produces fresh carrier refs for each saved
    artifact rather than reusing the first artifact's refs;
11. carrier refs are absent from analyst and PM provider messages, calculation
    display rows, diagnostics, report markdown, Reports projections, exports,
    logs, warnings, and every validation/rejection error path; malformed and
    duplicate-ref fixtures assert that returned errors do not echo the value;
12. missing carriers take the closed identity-incompatibility path before any
    model call and never produce evidence-absence prose; and
13. no existing event fact, source attribution, rights, freshness, or historical
    reader behavior changes merely because the additive carrier exists;
14. no ordering, counter, timestamp, event-volume, or cross-artifact correlation
    information is recoverable from `carrier_ref`: production minting uses
    independent cryptographic randomness, and tests reject counter-, time-,
    ordinal-, deterministic-hash-, or reproducible-UUID-shaped substitutes;
15. a historical `p29b_public_v1` package without the optional economic field
    validates and projects the existing not-reviewed section without backfill;
16. one injected approved FRED snapshot freezes exactly once under
    `artifact.public_evidence.economic_awareness_snapshot`, and readback performs
    zero active-store, cache, provider, source, calculation, or generation work;
17. absent, non-FRED, empty, malformed, or unsafe snapshots do not freeze an
    available economic section;
18. the preparation route resolves at most one normalized snapshot and the
    preparation service never performs an ambient store lookup or HTTP refresh;
19. repeated preparation of an artifact whose public evidence is already
    frozen preserves carrier refs byte-for-byte and never remints; and
20. package validation rejects one carrier ref reused between the SEC and FRED
    sections using a closed error that does not echo the ref; and
21. an artifact whose nested public-evidence economic section is populated
    projects that exact section into
    `SavedEvidencePackageRead.economic_awareness_snapshot`, and
    `calc_event_window` resolves its events rather than the legacy placeholder;
    the companion absent-field fixture retains the placeholder and produces no
    fabricated event.

All tests are offline and synthetic. No provider, source, database, live LLM,
or real-report access is authorized.

## Scope

Authorized implementation scope after Claude G PASS:

- additive saved-evidence schema models and validation;
- artifact-scoped carrier minting in SEC and economic-event normalization;
- frozen package assembly/readback plumbing; and
- focused schema, normalization, privacy, cache-isolation, and zero-rerun tests.

The economic bridge may additionally touch only:

- the additive optional field and package-level validation in
  `backend/app/schemas/reports.py`;
- the pure snapshot-to-saved-section adapter in
  `backend/app/services/economic_calendar.py`;
- explicit snapshot plumbing through
  `backend/app/api/routes/reports.py` and
  `backend/app/services/reports/agent_team_report.py`; and
- focused offline tests for those paths.

No CRUD, database model, migration, deterministic-summary, or new artifact
top-level field is authorized.

Out of scope:

- Track 3a calculation-envelope v2 or prompt-slot implementation;
- prompt, gate, threshold, PM, frontend, provider-selection, or source-policy
  changes;
- new source calls or additional retained source fields;
- globally stable event identity;
- migration or backfill of historical artifacts; and
- live generation, measurement, or sealed-holdout access.

## Sequence

1. Claude G reviews this contract and the carrier privacy boundary.
2. Codex C implements only after PASS.
3. Codex B reviews schema/readback and normalization compliance.
4. Claude G reviews the implementation privacy boundary.
5. Claude E resumes Track 3a event-slot wiring against the reviewed carrier.
