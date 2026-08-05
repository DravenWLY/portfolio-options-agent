# Phase 36 T7 Normalized Event Carrier Contract

Status: Claude G architecture/privacy review PASS; required non-echo,
non-correlatable-randomness, and rationale additions applied; ready for the
sequenced Codex C implementation handoff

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
    reader behavior changes merely because the additive carrier exists; and
14. no ordering, counter, timestamp, event-volume, or cross-artifact correlation
    information is recoverable from `carrier_ref`: production minting uses
    independent cryptographic randomness, and tests reject counter-, time-,
    ordinal-, deterministic-hash-, or reproducible-UUID-shaped substitutes.

All tests are offline and synthetic. No provider, source, database, live LLM,
or real-report access is authorized.

## Scope

Authorized implementation scope after Claude G PASS:

- additive saved-evidence schema models and validation;
- artifact-scoped carrier minting in SEC and economic-event normalization;
- frozen package assembly/readback plumbing; and
- focused schema, normalization, privacy, cache-isolation, and zero-rerun tests.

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
