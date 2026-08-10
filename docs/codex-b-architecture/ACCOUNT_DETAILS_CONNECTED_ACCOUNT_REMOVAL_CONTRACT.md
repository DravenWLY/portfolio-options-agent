# Account Details Connected-Account Removal Contract

Status: APPROVED FOR IMPLEMENTATION

Founder direction: add connected-account deletion, 2026-08-10

Product gate: Codex A PASS, 2026-08-10

## 1. Decision

The Broker connection page exposes one per-imported-account action named
**Remove from Portfolio Copilot**. Account Details remains a read-only account
inspection surface and exposes no removal affordance. The action removes
exactly one imported brokerage account from active Portfolio Copilot use. It
does not close the brokerage account, sell or move assets, revoke broker
authorization, disconnect the provider connection, or affect sibling imported
accounts.

The action is local and read-model scoped. Existing frozen reports remain
readable and are never recomputed. A removed provider account remains suppressed
during later connection refreshes until a separately reviewed restore workflow
exists.

## 2. Command Boundary

Add one endpoint:

```text
DELETE /users/{user_id}/account-details/{account_reference}
```

The command accepts only the existing opaque `acctref_...` reference. It must
resolve ownership through the same user-scoped broker-account boundary as the
Account Details read and sync routes. It must not accept a database UUID,
provider account identifier, provider connection identifier, account number, or
display label.

Success returns a strict reader-safe object:

```text
status: removed
message: <static success text>
```

The response must not return the removed reference, provider identity, internal
account identity, raw state, deleted row, balances, positions, or suppression
material. Wrong-user, malformed, missing, and already-removed references use the
existing static not-found boundary. The command is idempotent only at that
not-found boundary; it does not reveal whether a matching tombstone exists.

## 3. Transaction And Persistence

The service performs one database transaction:

1. Resolve and lock the active `BrokerAccount` through its owning
   `BrokerConnection.user_id` and opaque reference.
2. Revalidate that no account sync or account-scoped review is active.
3. Mark the `BrokerAccount` deleted and retain it only as the minimal provider
   re-import suppression tombstone required by the current unique key.
4. Scrub fields not required for suppression: `raw_payload`, `user_nickname`,
   account linkage, sync/freshness timestamps, and reader display metadata.
5. If no other active broker-account mapping uses the linked non-manual
   `Account`, mark that `Account` deleted so its balances and positions leave
   all active portfolio reads and calculations. Do not delete an active sibling
   account or a separately owned manual account.
6. Commit both state changes atomically.

The tombstone retains only the provider connection relationship and provider
account key needed to recognize the same upstream account. It is private,
non-reader-facing, non-model-facing, and excluded from logs and error text.

No physical deletion or cascade is required in this slice. Imported component
rows may remain as inactive historical data behind the deleted `Account`.
Frozen saved reports remain byte-stable and readable because their artifacts are
not rewritten, backfilled, or recomputed.

## 4. Re-Import Suppression

Connection refresh must resolve provider accounts without filtering out deleted
rows before deciding whether to create a new row. When the matching row has
`deleted_at` set, refresh skips that account and does not:

- create a replacement `BrokerAccount`;
- reactivate or relink the tombstone;
- create a new internal `Account`;
- fetch or normalize account-level balances or positions; or
- include the account in refreshed-account counts.

Other accounts on the same connection continue normally. Removing the final
account does not delete or disable the connection. A future restore action is a
separate product and architecture slice.

## 5. Active-Work Guard

Removal fails closed with HTTP `409` and one static reader-safe message while
either condition is true:

1. a `BrokerSyncRun` for the broker account is `queued` or `running`; or
2. a nonterminal pre-trade-check run is bound to the selected account.

The frontend may disable the action during its own selected-account refresh, but
the backend guard is authoritative.

The pre-trade-check admission ledger must retain a keyed, non-reversible digest
of the selected opaque account reference for this guard. The digest is private,
uses the existing admission digest key with a distinct domain, and is never
returned by progress/read routes. Historical runs may have `null`; absence never
establishes that removal is safe for a newly admitted selected-account run.

The response never distinguishes sync from review activity and never exposes a
run, gate, provider, or status code.

## 6. Reader Copy

The action appears only in the imported account row within its Broker connection
card. It never appears on Account Details, account selector cards, portfolio
summary cards, or report surfaces.

Section action:

```text
Remove from Portfolio Copilot
```

Section description:

```text
Stop using this account in portfolio views and future pre-trade checks. Your brokerage account will not be changed.
```

Confirmation title:

```text
Remove {account_display_name} from Portfolio Copilot?
```

The safe backend display label and account kind may be shown. No other account
or provider data enters the dialog.

Confirmation body:

```text
Current imported balances, positions, and snapshots for this account will be removed from active Portfolio Copilot views and future checks.

Existing saved reports will remain available as historical records. Portfolio Copilot will retain a minimal record to prevent this account from being imported again during connection refreshes.

This does not close the brokerage account, sell or move assets, revoke broker authorization, disconnect other accounts, or change anything at your brokerage.

This action cannot be undone in this version.
```

Buttons are `Cancel` and `Remove account`. One explicit modal confirmation is
required; typed-name confirmation is not.

Conflict copy:

```text
This account can't be removed while Portfolio Copilot is updating or using it for a review. Wait for the activity to finish and try again.
```

Success copy:

```text
{account_display_name} was removed from Portfolio Copilot. Your brokerage account was not changed.
```

If no accounts remain:

```text
No accounts are currently available in Portfolio Copilot.
```

## 7. Frontend Behavior

After success, the frontend reloads the Broker connection/account lists from the
backend. It does not splice account data or infer a replacement from a removed
reference. If the connection has no remaining imported accounts, its existing
empty-account state is rendered. Account Details reflects the removal on its
next ordinary backend read and contains no removal-specific state.

The Broker account read model supplies the opaque `acctref_...` value used by
the command as a backend-owned field. The frontend must not derive it from the
broker-account UUID, provider identifiers, display labels, or list order.

The confirmation is an accessible modal with focus containment, Escape and
Cancel support, return-focus behavior, `aria-modal=true`, and an explicit busy
state while the command is in flight. A failed command leaves the account and
dialog context intact. Double submission is prevented locally and made harmless
by the backend row lock and not-found boundary.

## 8. Required Verification

Synthetic backend tests must prove:

1. one owned account is removed while sibling accounts and the connection stay
   active;
2. wrong-user, malformed, missing, and repeated commands disclose no tombstone;
3. queued/running sync blocks removal without state changes;
4. active selected-account review blocks removal through the private digest;
5. removal scrubs nonessential broker-account fields and hides the linked
   non-manual account from portfolio/account-detail/review-candidate reads;
6. a shared active mapping or manual account is not incorrectly deleted;
7. refresh sees a tombstone and skips re-import without provider-account detail
   acquisition or normalization;
8. unrelated accounts still refresh;
9. saved report list/detail readback remains byte-stable and performs no source,
   provider, calculation, or generation work; and
10. response and validation errors contain no account/provider/internal IDs,
    command payload, digest, tombstone fields, balances, or positions.

Synthetic frontend tests must prove:

1. the control exists only on an imported account row in the Broker connection
   surface and is absent from Account Details and selector cards;
2. the exact confirmation and non-brokerage-effect copy renders;
3. Cancel/Escape perform no request and restore focus;
4. confirm sends only user ID plus opaque account reference once;
5. success reloads the Broker connection/account lists and shows safe success
   copy;
6. conflict uses the static active-work copy;
7. selector cards remain free of removal controls; and
8. no provider IDs, account IDs, raw statuses, or financial values enter the
   dialog or command payload.

## 9. Implementation Sequence

1. Codex C implements the backend command, private review-account digest,
   scrubbed tombstone behavior, refresh suppression, and synthetic tests.
2. Codex B reviews ownership, transaction, historical-readback, suppression,
   active-work, and privacy boundaries.
3. Codex F implements the Broker account-row action, accessible confirmation,
   API binding, reload behavior, and synthetic tests. Account Details receives
   no removal control.
4. Codex B performs final contract review and the visible surface receives its
   normal UI-safety review before isolated commits.
