# Phase 36 T7 Calculation Envelope v2 Contract

Status: **APPROVED FOR COORDINATED IMPLEMENTATION / Codex B contract decision
recorded 2026-08-06; Claude G architecture/privacy PASS, including the
`calculation_slot_ref` amendment, recorded 2026-08-08**

Amendment status 2026-08-11: **Claude G contract PASS** for replacing the
borrowed pre-dispatch `note_fact_contract` code with the structural
`fact_namespace_not_addressable` code. Offline implementation is authorized;
shipping and live execution remain blocked on implementation review and Claude
H's rendered-label review.

Owner: Codex B

Depends on:

- Track 2 evidence bindings (`be56000`);
- normalized event carriers (`ccb2ab0`, `5e1d981`, `1dded3a`); and
- Track 3a R2 fact-slot identity design.

## 1. Decision

New Track 3a calculation generation uses `p36_calc_envelope_v2`. Historical
`p36_calc_envelope_v1` results remain readable exactly as frozen, but are not
eligible for Track 3 fact-slot projection.

The v2 calculation envelope adds two pieces of backend-owned identity:

1. every `value_labels` row carries a `slot_id`; and
2. the result carries structured `invocation_args` copied from the canonical,
   backend-validated `ToolRequest.args` used for that deterministic invocation.

Neither identity is model-authored. Neither is encoded into display text,
`fact_key`, `scope`, a hash, or a positional ordinal.

## 2. Exact Shapes And Versions

Supported calculation-envelope versions are defined once:

- `p36_calc_envelope_v1`; and
- `p36_calc_envelope_v2`.

Version-specific validation is exact:

| Version | `value_labels` row keys | Invocation identity |
| --- | --- | --- |
| v1 | `fact_key`, `value_label`, `unit_label` | absent |
| v2 | `fact_key`, `slot_id`, `value_label`, `unit_label` | top-level structured `invocation_args` required |

The outer frozen tool-run artifact remains `p36_tool_run_freeze_v1`. Historical
v1 artifacts receive no migration, backfill, inferred slot, recomposition,
refetch, or provider call.

New deterministic calculation emission uses v2. If a v1 calculation result
reaches new Track 3 generation, the backend fails closed before exposing a fact
namespace or calling the model. The terminal uses an existing reviewed closed
withheld/unavailable boundary and must not claim that evidence was absent.

## 3. Slot Identity

`slot_id` is unique within one tool result and comes from the reviewed slot
declaration used by both emission and projection:

- single-instance and compacting facts use their declared `fact_key` identity;
- freshness multi-instance facts add the normalized section-key discriminator;
- macro multi-instance facts add the normalized series `fact_key`
  discriminator; and
- event facts add the frozen calculation-slot alias attached to the normalized
  event carrier.

Stability is scoped to the frozen artifact and its readback. It is not a
cross-artifact identity guarantee. In particular, an event receives a fresh
artifact-local carrier in each independently constructed artifact so saved
reviews cannot be correlated through a globally stable event identifier.

The calculation envelope is projected into frozen tool-run audit records and
validation/error surfaces whose exclusion rules are weaker than the saved
evidence package's normalized-carrier boundary; copying `carrier_ref` would
therefore move it from protected evidence into a less-protected surface. That
boundary justifies a separate `calculation_slot_ref` rather than copying,
transforming, or hashing `carrier_ref`.

`SavedNormalizedEventCarrierRead` carries the additive historical-compatible
field `calculation_slot_ref: str | None = None`. New normalization mints
`calculation_slot_ref` independently from `carrier_ref` with a fresh
cryptographically random 16-byte token rendered as
`evslot_<32 lowercase hexadecimal characters>`. The alias is artifact-local
and is never derived from the carrier, provider data, event date, label,
position, order, counter, timestamp, or a composite. Carrier and calculation
alias shape and package-wide uniqueness are validated independently.

The calculation layer copies the alias exactly and never invents event identity.
Historical events without the alias fail the complete event calculation closed;
they receive no migration, inference, or backfill. The alias is confined to the
internal frozen normalized carrier and calculation envelope. It is excluded
from reader and API projections, model evidence and prompts, diagnostics,
warnings, ordinary logs, and validation-error input echoes. Projection produces
a third, separate opaque model-facing slot.

Deduplication is by `slot_id`, not `(fact_key, value_label)`. Distinct slots
with identical fact keys and values remain distinct. An undeclared slot, a
duplicate slot in one result, or an event without a normalized carrier fails
closed.

### 3.1 Event Identity Spaces Register

This register is the single inventory of event identifiers. A fourth identity
space requires a contract amendment and a review of the complete set.

| Identity | Purpose and lifetime | Allowed surfaces | Required exclusions |
| --- | --- | --- | --- |
| `carrier_ref` (`evcar_...`) | Random artifact-local identity minted by normalized-event construction. | Internal frozen saved-evidence carrier only. | Calculation envelope, model/reader/API projections, diagnostics, warnings, logs, and validation-error input echoes. |
| `calculation_slot_ref` (`evslot_...`) | Independently random artifact-local alias copied into the calculation-side slot. | Internal frozen carrier and calculation envelope only. | Model/reader/API projections, diagnostics, warnings, logs, and validation-error input echoes. |
| Model-facing fact reference | Per-projection opaque reference created by Lane B. | Reviewed model evidence payload and in-memory resolution only. | Frozen source carrier identity, calculation alias, reader/API projections, and ordinary logs. |

### 3.2 Model-Facing Reference Grammar And Allocation

The model-facing fact-reference grammar is:

`C{calculation}I{invocation}F{fact}`

The exact current shape is `^C(?:[1-9]|1[0-5])I[1-9][0-9]*F[1-9][0-9]*$`.
For example, `C3I1F1` identifies one offered fact without carrying its fact key,
tool name, internal `slot_id`, carrier reference, calculation alias, argument
name, or argument value. Adding another calculation identifier or changing this
grammar requires a contract amendment and review.

Allocation is backend-owned and occurs once across the complete role request:

1. The calculation component comes from the single reviewed calculation-ID
   catalogue. An unknown calculation fails closed; it never receives a shared
   fallback such as `C0`.
2. Distinct invocations are grouped by the structured identity
   `(role_name, tool_name, canonical invocation_args)`. Within each calculation,
   those identities are sorted canonically and assigned `I1`, `I2`, and so on.
   The raw identity and argument values are never rendered into the alias.
3. Within an invocation, validated internal slots are sorted by `slot_id` and
   assigned `F1`, `F2`, and so on. Input tool-result order and value-row order
   therefore cannot change the mapping for the same frozen request.
4. Exact duplicate invocations share one canonical offered namespace because
   they are interchangeable deterministic calls. If duplicates disagree on
   their validated result rows, the request fails closed rather than selecting
   one by position.
5. Allocation and response resolution consume the same in-memory registry.
   References are unique within the complete role request. Global-per-run or
   cross-role uniqueness is neither required nor permitted.

These ordinals are intentionally projection-local. Positional allocation is
correct at this layer because a model-facing reference needs stability only
within one request and its response-resolution step. It is not frozen, logged,
returned through reader/API projections, or reused across runs. This differs
from internal slot identity, which must remain stable across deterministic
generation and frozen readback.

Missing or malformed invocation identity, an undeclared or duplicate slot, an
alias collision, an unknown calculation, or failure to build one total registry
causes the request to fail closed before provider dispatch with
`fact_namespace_not_addressable`. This precondition code means that the
calculation-envelope shape has no eligible slot-addressable namespace. It is
structural, never transient, is not a fact-contract failure, and carries no
response-path cause count. After dispatch, every returned reference
must resolve exactly once through that registry; unknown, duplicate, unresolved,
or multiply resolved references are withheld with `note_fact_contract` and an
attributed closed cause. Neither failure path may expose internal identity or
render evidence-absence prose.

## 4. Invocation Identity

Resolution identity is:

`(role_name, tool_name, canonical invocation_args)`

`invocation_args` is an exact structured mapping of backend-validated argument
names and values. It is not taken from model text after validation, not hashed,
not string-packed, and not stored in `ToolResult.scope`. Unknown arguments and
noncanonical values fail validation. Empty-argument calculations carry an empty
mapping. A different argument set is a distinct invocation and cannot be
shadowed by first matching only `tool_name`.

Only reviewed safe calculation arguments may be retained. The v2 result must
not add a symbol, user/account reference, source identifier, raw payload,
provider field, carrier reference, or private portfolio value through
`invocation_args`.

## 5. Two-Lane Implementation Split

The implementation is deliberately sequential and has two non-overlapping
owners.

### Lane A: emission and envelope validation - Codex C

Codex C owns:

- the supported-version constants and version-specific exact validation in
  `backend/app/services/agent_team/tools/envelopes.py`;
- the v2 `invocation_args` carrier populated from the validated request;
- slot declarations and `slot_id` emission in
  `backend/app/services/agent_team/tools/calculations.py`;
- independent normalized-event calculation-alias minting and calculation-side
  copying of that alias;
- deterministic envelope, historical-v1, collision, compacting, and
  multi-invocation tests.

Lane A does not alter prompts, atom parsing, model requests, composition,
function bindings, or Track 3 resolution. It lands and is reviewed before Lane
B edits orchestration consumers.

### Lane B: projection and resolution - Claude E

Claude E owns:

- v2 fact-label projection and slot-preserving deduplication;
- opaque model-facing fact-slot creation;
- resolution by role, tool, and structured pinned arguments;
- Track 3 v1 precondition withholding under
  `fact_namespace_not_addressable` before model dispatch;
- total resolution assertions and closed failure routing; and
- Track 3 composition/orchestration tests in
  `backend/app/services/agent_team/orchestration/tool_mediated_runner.py` and
  its directly owned projection helper surfaces.

Lane B consumes Lane A's reviewed envelope. It does not generate slot IDs,
normalize source events, change deterministic calculations, or reinterpret
invocation arguments.

## 6. Required Verification

1. Historical v1 artifact readback is byte-stable with no rerun or backfill.
2. v1 and v2 use their exact row shapes; mixed or unknown shapes fail closed.
3. New calculation generation emits v2 only.
4. A v1 result on the Track 3 path returns
   `fact_namespace_not_addressable` with no fact-contract cause and causes no model
   call, fact exposure, or evidence-absence prose.
5. Two distinct slots with identical `fact_key` and `value_label` both survive
   projection.
6. Compacting-tool slots remain stable across two history lengths and the
   return-window zero-prior-close path.
7. Freshness and macro multi-instance discriminators are stable data identities,
   not ordinals or display labels.
8. Same-date events remain distinct through independently minted calculation
   aliases; missing aliases fail closed without exposing either event identity.
9. Different validated argument sets for the same role/tool never resolve to
   one another; exact duplicates are interchangeable.
10. Diagnostics, warnings, ordinary logs, reader/API projections, model
    payloads, and every validation-error serialization contain neither event
    identity nor private command input. The internal frozen calculation envelope
    may contain only `calculation_slot_ref`, never `carrier_ref`.
11. No gate threshold, safety rule, provider, source, PM prompt, frontend, or
    frozen historical schema behavior changes.

## 7. Review And Sequence

1. Claude G reviews this contract, the event identity-spaces register, and the
   complete residual-disclosure register. **PASS recorded 2026-08-08.**
2. Codex C implements and checkpoints Lane A.
3. Codex B reviews Lane A against this contract.
4. Claude E implements Lane B against the reviewed envelope.
5. Codex B and Claude G review the combined boundary before any live run or
   measurement.

Active v2 emission may land only in a coordinated green checkpoint with Lane B,
or must remain dormant until Lane B is ready. No live run or measurement is
authorized by this contract.
