# Phase 36 T7-G-N4M-1 — Sealed Synthetic-Prose Capture Contract

Status: proposed — for Claude G architecture/privacy review, then Codex C
Owner: Claude E
Mode: design only. No implementation, no provider calls, no live run.

## 1. What this authorizes, and why it is an exception

Every diagnostic in this programme is closed-code and integer-only: no prose,
no labels, no identifiers. This contract authorizes **one narrow exception** —
retaining model prose — because the founder cannot judge readability
(N4-A §7.8: *does an 11–13 atom note read as analysis or as a list of
caveats?*) from outcome codes.

The safety argument is that prose generated from synthetic evidence carries no
real account data. **That argument only holds if synthetic provenance is
enforced rather than assumed**, so §2 is the precondition for everything else.
Nothing in this contract relaxes any output gate, safety scan, or privacy rule.

## 2. Synthetic provenance gate (precondition, fail-closed)

Capture is refused unless **all** hold at write time:

1. the evidence package was constructed from N4 synthetic fixtures and carries
   the batch's synthetic attestation marker;
2. the run is bound to **no** saved-review id, account scope, selector, or
   portfolio context;
3. no source, broker, or provider-evidence lane was live for the run;
4. the opt-in flag (§5) is set.

Failing any condition writes **no prose** and records a closed rejection code.
Operator intent is never sufficient — the gate is a property of the run, not a
declaration about it.

## 3. Storage boundary

Prose and measurement never share a file, a directory, or a process write path.

| Content | Location | Reader |
| --- | --- | --- |
| Closed-code measurement JSON | `reports/p36-n4m-1/metrics/` | Codex C, Claude E, Claude G |
| Prose, development half | `reports/p36-n4m-1/prose/dev/` | prompt/eval work |
| Prose, sealed half | `reports/p36-n4m-1/prose/sealed/` | **Codex G only** |

`reports/` is gitignored and is the established location for private run
artifacts; no ad hoc archive location may be created. Claude E does not read
any of these paths.

**Join key.** A prose record carries `batch_id`, `note_index`, `role_name` and
nothing else identifying. The measurement JSON carries the same `note_index`.
That permits a reviewer to correlate a sample with its record while keeping
each file's content strictly on its own side: **prose files contain no outcome
codes, scores, or word counts; measurement files contain no prose.**

## 4. Allowlist — exactly what may be written to a prose record

- the model's atom/item texts, verbatim;
- the backend-composed section text for that note;
- `batch_id`, `note_index`, `role_name`, and the synthetic-fixture id.

Nothing else. Explicitly excluded, and each is a write-refusal if detected:
real account data, saved-review or report artifacts, source data, identifiers
of any kind, credentials, prompt envelopes, system prompts, raw provider
payloads, provider metadata, request/response bodies, URLs, and file paths.

## 5. Flag, stdout, retention, teardown

- **Opt-in flag:** `POA_N4M_PROSE_CAPTURE`, default unset. Unset means the code
  path is inert — not merely skipped at the end, but never constructing a
  prose record at all. Normal runs, test runs, and the measurement batch's own
  default configuration all leave it unset.
- **No-stdout rule:** captured prose is written to file only. It is never
  printed, logged, echoed to a console, returned through an agent-visible
  channel, included in an exception message, or attached to a diagnostic
  record. A traceback must not be able to carry it.
- **Retention:** prose exists until the readability review closes, and no
  longer than **14 days** from `batch_id` creation. Expiry is enforced by the
  teardown step, not by convention.
- **Teardown:** a documented cleanup removes both halves and verifies no prose
  file remains outside the two designated directories. Teardown is required
  before the batch is considered complete, and its result is recorded as a
  closed code.

## 6. Failure behavior — safety scans before capture

Every candidate prose record passes the existing output-safety scans **before**
any bytes are written: secret-like values, identifier and account patterns,
source-leak and URL patterns, and private-value scans. **Rejected prose is
never written, in whole or in part**, and the rejection record contains the
closed reason code only — never the offending text, never a fragment, never a
character offset that could localize it.

**One distinction is load-bearing.** Prose that fails the *note validators*
(no-facts, advice boundary, structure) **is retained** — those failures are
exactly what readability review needs to see, and the prose is synthetic-derived
and safe. Prose that fails a *safety scan* is **discarded** — that content is
unsafe to retain regardless of provenance. Conflating the two would either
destroy the sample or retain the wrong thing.

A safety-scan rejection is also a signal in its own right: on synthetic
evidence it should be rare, and a non-trivial rate means the batch is
generating content it should not, which halts the batch for review.

## 7. Sealed / development split

- The split is assigned **at generation**, from a seed recorded **before** the
  batch runs. Nobody may inspect the corpus and then choose which half to seal.
- Assignment is deterministic from `(seed, note_index)` and is written to the
  measurement side, so the split is auditable without reading prose.
- The sealed half is Codex G's for independent acceptance review. It is not a
  tuning input for anyone.
- **Reading the sealed half is permitted but consumes it.** If the sealed half
  is read by anyone other than Codex G for acceptance, that is recorded and no
  further tuning may be measured against it — a fresh sealed set is required.

## 8. Founder-readable sample

Produced later, on request, from the **development half**. It contains:

- the composed section text for each sampled note, as a reader would see it;
- accompanying metadata, closed-code only: `role_name`, item/atom count, count
  of dropped items with their closed outcome codes, composed word count, and
  the accept/withhold outcome.

It must **not** carry: the batch's tuning state, per-rule statistics, any
identifier, any fixture internals, or anything from the sealed half. Sampling
is stratified by role and includes at least one accepted and one withheld note
per role, so the founder sees both the intended output and a realistic failure.

If the founder elects to read sealed prose, §7's consumption rule applies and
must be stated at the point of the request, not afterwards.

## 9. Review gates

1. **Claude G** — architecture/privacy review of this contract, and of §2's
   attestation mechanism specifically, since it is the single point on which
   the whole safety argument rests.
2. **Codex B** — confirmation that no read-contract, schema, or artifact
   surface is expanded. This path writes only to `reports/` and adds no field
   to any saved model.
3. **Codex C** — implementation, gated on both, with the §10 matrix green.
4. **Codex G** — takes custody of the sealed half at generation time, not
   afterwards.

## 10. Test matrix

| # | Case | Required outcome |
| --- | --- | --- |
| 1 | Flag unset | No prose record constructed; path provably inert |
| 2 | Flag set, synthetic attestation absent | Refuse; closed rejection code; zero bytes written |
| 3 | Flag set, run bound to any saved-review/account scope | Refuse; zero bytes written |
| 4 | Safety scan fires (secret-shaped, identifier, URL, source-leak) | Prose not written; rejection code only; the offending string appears in no file, log, or exception |
| 5 | Note validator fails (no-facts / advice / structure) | Prose **is** retained; readability review needs it |
| 6 | Normal capture | Bytes land only in the designated directory; nowhere else on disk |
| 7 | Split assignment | Matches the pre-recorded seed; recorded on the measurement side |
| 8 | Separation | Measurement JSON contains no prose; prose files contain no outcome codes or scores |
| 9 | No-stdout | Captured prose appears in no stdout, stderr, log, or agent-visible channel, including on an exception path |
| 10 | Retention/teardown | Teardown removes both halves; verifies no prose outside the two directories; expiry enforced |
| 11 | Founder sample | Contains only §8's allowlist; carries nothing from the sealed half |
| 12 | Injection canary | A synthetic fixture containing a secret-shaped and a URL-shaped string produces a safety rejection, and that string is never written anywhere |

Case 12 is the load-bearing one: it proves §6 by construction rather than by
inspection, on the one input designed to defeat it.
