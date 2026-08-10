# Account Details Selector Card Read Contract

Status: APPROVED FOR IMPLEMENTATION

Product gate: Codex A PASS, 2026-08-10

## 1. Purpose

The Account Details selector identifies an account and lets the reader select
it. It is not a portfolio summary, provider-status panel, or source-provenance
surface. Financial values, source attribution, freshness detail, timestamps,
and remediation guidance remain in the selected-account detail panel.

## 2. Reader Contract

Each normal healthy selector card renders only:

1. `display_label`: the backend-owned user-facing account name or nickname.
2. `account_kind_label`: the backend-owned reader-friendly account kind.

Selection is conveyed by the card's selected styling and `aria-pressed` state.
A healthy account renders no provider, connection, health, or scope badge.

The card must not render:

- provider or adapter names;
- healthy `Connected` or `Synced` text;
- totals, cash, exposures, position counts, or other financial values;
- hidden, unavailable-field, or demo placeholders;
- account numbers, account-number suffixes, or raw identifiers;
- raw connection, sync, or freshness codes; or
- routine synchronization timestamps.

## 3. Health State

Add one nullable backend-owned field to `AccountDetailAccountRead`:

```text
selector_health_state:
  reconnect | unavailable | sync_issue | snapshot_stale | null
```

`null` means the selector card is healthy and renders no health badge. The
backend computes exactly one non-null state using this priority:

1. `reconnect`
2. `unavailable`
3. `sync_issue`
4. `snapshot_stale`

The frontend maps the closed states to the exact reader labels `Reconnect`,
`Unavailable`, `Sync issue`, and `Snapshot stale`. It must not infer health from
`connection_status_label`, `broker_snapshot_freshness`, caveat codes, provider
fields, or timestamps.

The existing detailed connection and freshness fields remain available to the
selected-account panel. This additive field is a lossy selector projection; it
must not carry provider names, diagnostics, reason codes, or remediation text.

## 4. Scope Badge

The Account Details page is not an active review workflow, so its selector
cards render no scope badge. A future reviewed selector embedded in an active
review workflow may project one backend-owned state:

- `review_account` -> `Review account`
- `context_only` -> `Context only`

`Out of scope` is not approved reader copy. Existing `scope_roles` must not be
translated into a new badge on Account Details without a separate product
decision.

## 5. Duplicate Names

`display_label` remains the only name rendered by the frontend. The backend
must make it unique within the returned account list before serialization.

Preference order:

1. a unique user-owned nickname;
2. the approved brokerage/account-kind display name when unique;
3. a stable non-sensitive suffix such as `Account 1` / `Account 2` when a
   collision remains.

The backend may order colliding records by creation time with its opaque primary
key as an internal tie-breaker; only the neutral ordinal is rendered. The label
must not contain an account number, account-number suffix, provider account ID,
database UUID, or caller-provided array position. The frontend must never add
its own suffix.

The current iteration-order suffix in `_account_display_label` does not satisfy
this rule. Backend implementation must assign duplicate ordinals from a stable
backend ordering before constructing the final read objects. Historical stored
records are unchanged because the label is a read projection.

## 6. Required Verification

Synthetic tests must prove:

1. A healthy card payload has `selector_health_state=null`.
2. Each exceptional input produces its one approved state and no lower-priority
   state can override a higher-priority state.
3. Provider and raw status values do not appear in the new field.
4. Reordering input rows does not change final duplicate display labels.
5. Duplicate labels expose no account number, provider account ID, database
   UUID, or raw provider value.
6. The frontend renders healthy cards as name plus kind only.
7. The frontend renders at most one exact health badge.
8. The frontend renders no provider, healthy status, financial value,
   placeholder, identifier, count, or timestamp in a selector card.
9. Selection remains visually clear and exposed through `aria-pressed`.
10. The selected-account panel retains its existing total, source, freshness,
    timestamp, and remediation content.

## 7. Implementation Sequence

1. Codex C adds the closed nullable health projection and stable duplicate-label
   construction with backend tests.
2. Codex B reviews the backend read boundary.
3. Codex F consumes only the reviewed fields and updates the selector cards.
4. Codex B reviews contract binding; the visible surface receives its normal UI
   review before commit.
