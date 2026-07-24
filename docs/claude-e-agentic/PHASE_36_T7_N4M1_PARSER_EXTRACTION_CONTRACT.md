# Phase 36 T7-G-N4M-1 — Analyst-Note Response Extraction Contract

Status: proposed — for Claude G safety review, then Codex B surface check, then
Codex C. Production parser slice.
Owner: Claude E (extraction-contract design)
Mode: design only. No implementation, no live run, no provider call.

## 1. The gap (confirmed)

`parse_analyst_note_diagnostic` calls `json.loads(content)` at
`analyst_note.py:166` and returns `note_unparseable` on any failure. The
one-case live validation returned `finish_reason=stop`, `provider_status=ok`,
`json_object_found=true`, `wrapped_in_code_fence=true`,
`has_leading_or_trailing_text=true`: valid atoms inside a markdown fence with
surrounding prose. `json.loads` rejects that at the first backtick.

The atomic redesign was only ever exercised against a fake provider emitting
bare JSON, so this class of failure had never been seen. The measurement gate
surfaced it at a handful of diagnostic calls, before the paid batch — which is
what it was for.

**Scope of this fix (corrected after Codex B's surface check, 1119/1851
confirmed).** Repairing `parse_analyst_note_diagnostic` does **not** by itself
cover the production report-generation path. The runner has two earlier fork
points that call their own bare `json.loads` and reject fenced content *before*
the shared parser is ever reached:

- `tool_mediated_runner.py:1119` — the analyst tool-request / note fork. Fenced
  content raises at `:1119` and returns `note_unparseable`, never reaching
  `parse_analyst_note_diagnostic` at `:1127`.
- `tool_mediated_runner.py:1851` — the PM response fork, identical shape:
  fenced content returns `None` at `:1852` before any shared parse.

So this slice repairs the **measurement path** (which calls the shared parser
directly) and the **`:1127` fall-through only** — the latter reached only by
content that already survived the `:1119` bare `json.loads`, i.e. non-fenced.
**Full production report coverage requires the runner-gate follow-up (§8):**
routing `:1119` and `:1851` through the same `extract_one_object` primitive.
That follow-up is REQUIRED before another live *production* report, and is NOT
required before the synthetic measurement batch this contract unblocks.

## 2. The extraction primitive

One function, inserted **before** the existing typed parse. It changes nothing
about what a valid atom is; it removes transport wrapping only.

```
extract_one_object(content) -> (dict | None, reason)
  1. Try json.loads(content). If it yields a dict, return it unchanged.
     (Bare JSON keeps its exact current path — the common path is untouched.)
  2. On failure, enumerate every COMPLETE, BALANCED, TOP-LEVEL {...} span,
     string-aware (see §2.1). If the count is not exactly 1 -> note_unparseable.
  3. json.loads that one span. If it yields a dict, return it; else
     note_unparseable.
```

Only the returned dict flows forward, into the **existing** `atoms` loop and
every existing no-facts / advice / structure / gate check, unchanged.

### 2.1 Precise definitions (boundary 5: two implementations must agree)

- **Top-level object:** a `{` that opens at brace-depth 0 and its matching `}`
  that returns depth to 0. Braces are counted only outside JSON string
  literals — a scanner tracks string state and backslash escapes, so `{` and
  `}` inside a string value never affect depth. This is what makes
  `{"text":"the set {a,b} was reviewed"}` a single object, not three.
- **Complete/balanced:** a span is counted only when depth returns to 0. An
  unclosed `{` at end-of-content forms no span.
- **Count semantics:** 0 spans → reject; exactly 1 → use it; **2 or more →
  reject, never select one.** Enumeration is deterministic and total, so there
  is no ambiguous case to resolve — "ambiguous" collapses into ">1 → reject".
- **"Surrounding prose" and "a code fence" are not parsed at all.** Backticks,
  language tags, preamble, and postamble are simply the characters outside the
  one balanced span. They are never interpreted, only ignored.

### 2.2 A deliberate consolidation — flag for Claude G

Claude G's smallest-shape sketch was "strip a single surrounding fence, **and/
or** extract exactly one object." I collapsed that to the **single object-
extraction primitive** and do **not** strip fences as a separate step, because
the two-step form is strictly less safe on one case:

> a fenced valid object **and** a second `{...}` somewhere in the prose.

Fence-stripping-first would isolate the fenced block and parse it — i.e. it
would *guess* the fenced object is the note, violating "never guess which
object is the note." The single primitive sees two top-level objects and
**rejects**. The consolidation is therefore more aligned with boundary 1, not a
shortcut around it. Requesting explicit confirmation, since it deviates from the
literal wording.

## 3. Mapping to the non-negotiable boundaries (each verified)

| Boundary | How the design satisfies it | Verified |
| --- | --- | --- |
| 1. Exactly one object; 0 / >1 / non-dict / ambiguous → reject | §2 step 2 enumerates all top-level spans; only `len == 1` proceeds; the span must `json.loads` to a dict | `multiple-objects`, `malformed`, `none`, `list-not-dict` all → `note_unparseable` |
| 2. Envelope discarded; surrounding text never reaches an atom, section, diagnostic, or report | Only the parsed dict flows forward; composition already builds atoms from `function`/`claim_type`/`text` fields, never from `content` | **The critical case:** preamble with `you should reduce the position`, `sk-…SECRET…`, and `account 48213-99` around a clean object → atoms parse, **zero** preamble tokens in atom text or any field |
| 3. Content validation unchanged | The primitive returns a dict into the identical existing typed parse and note validators; not one check is relaxed | bare and unwrapped inputs yield the **same atoms** through the same path |
| 4. Raw response never persisted/logged | `content` is already in memory; `content[a:b]` is a transient slice; only closed codes reach the diagnostic | design property; test 9 asserts no content on any channel |
| 5. Deterministic and bounded | §2.1 fixes the span semantics; the scanner is a single linear pass with no heuristics | `brace-in-string` proves string-awareness is deterministic |

Prototype outcomes (synthetic, no live call):

```
bare             -> PARSE      multiple-objects -> REJECT
fenced-only      -> PARSE      malformed        -> REJECT
preamble-only    -> PARSE      none             -> REJECT
postamble-only   -> PARSE      list-not-dict    -> REJECT
fenced+preamble  -> PARSE      brace-in-string  -> PARSE
CRITICAL poisoned-preamble -> PARSE atoms=1, preamble leakage = NONE
```

## 4. Prompt nudge — recommended, but a SEPARATE slice

The parser must be robust regardless, since models fence whether or not asked
not to — so the nudge is not part of this slice. But it is worth doing on its
own, because it reduces the one false-rejection class the primitive has by
design: a legitimate note whose *preamble* happens to contain a `{...}` (e.g.
an illustrative `{...}`), which the primitive correctly rejects as ">1 object".
Fewer envelopes means fewer such rejections and fewer wasted re-asks.

Recommendation: after this parser slice lands and the fresh one-case Gemini
validation passes, a separate reviewed change adds one line to the K3B/N4 note
shape — *"return the JSON object alone, with no code fence and no surrounding
text"* — through the static-prompt review path. **Not folded in here.** The
parser change stands alone and is the load-bearing fix.

## 5. Test matrix (synthetic, no live call)

| # | Case | Required outcome |
| --- | --- | --- |
| 1 | bare JSON | parses — regression, common path untouched |
| 2 | fenced-only | extracts, parses to the same atoms as bare |
| 3 | preamble-only | same atoms as bare |
| 4 | postamble-only | same atoms as bare |
| 5 | fenced + preamble | same atoms as bare |
| 6 | two+ top-level objects | reject `note_unparseable` |
| 7 | malformed / none / list-not-dict | reject `note_unparseable` |
| 8 | brace inside a string value (bare) | one object, parses correctly — but note this takes the **bare** path and does **not** exercise the scanner |
| 8b | **fenced** string value containing an escaped quote then a brace, e.g. `he said \"done\" and left } here` | forces the scanner path (fails `json.loads` first); one object, parses correctly |
| 8c | **fenced** string with a **single** escaped quote then a brace, e.g. `she said \" then } done` | **Assert on the outcome:** the real (escape-aware) extractor recovers the valid note. This is the discriminating case — an escape-**unaware** scanner rejects this valid note (whether it miscounts to zero spans or to one truncated span that then fails `json.loads` depends on the specific bug). Do **not** assert a specific naive span count; assert only that the shipped extractor accepts and recovers the note, so the test is robust to how a broken implementation miscounts. |
| 9 | **boundary-2 poison:** preamble carrying an advice phrase, a secret-shaped string, and an identifier around a clean object | atoms parse from the object; **none** of the preamble content appears in any atom, composed section, or diagnostic |
| 10 | the actual one-case shape (fenced + surrounding text) | now yields a parsed result — the regression that started this slice |
| 11 | raw-content non-leak | on reject and on accept, `content` appears in no diagnostic, log, stdout, or exception message |

Test 9 is load-bearing: it proves boundary 2 on the one input designed to
defeat it, and it is the reason this is a safety review and not a parsing
tweak. The extraction runs on **untrusted** model output, so the envelope must
be treated as hostile, not merely noisy.

## 6. Surface check (for Codex B)

No schema, read-contract, route, source, provider, PM, or report-generation
change. One new pure function in `analyst_note.py` and one call site ahead of
the existing `json.loads`. `note_unparseable` is an existing closed code; no
new outcome code is added. The composed-section and diagnostic surfaces are
untouched.

## 7. Sequence

Claude G safety review (§2.2 consolidation, §3 boundary 2) → Codex B surface
check → Codex C implements the primitive + §5 matrix → Claude G reviews the
diff → a fresh one-case Gemini validation confirms real output parses
end-to-end → Claude G brings the founder the explicit go for the paid 120-case
batch. The batch stays stopped until then. The §4 prompt nudge follows as its
own reviewed slice.

## 8. Queued follow-up — runner-gate slice (production coverage)

Logged after Codex B's surface check surfaced the 1119/1851 fork points (§1).

**Slice:** route the runner's analyst response handling
(`tool_mediated_runner.py:1119`) and PM response handling (`:1851`) through the
same `extract_one_object` primitive, so fenced provider output is unwrapped
before their bare `json.loads`, exactly as the shared parser now does. Every
safety boundary in §2–§3 applies unchanged at both fork points — most
importantly boundary 2 (envelope discarded; only the parsed dict flows
forward), which must be re-proven at each site because each composes prose
independently.

**Gating:**
- **REQUIRED before another live *production* report.** Until it lands, a real
  production report with fenced analyst or PM output still fails at `:1119` /
  `:1851` — a fail-*safe* outcome (reject, not leak), but a functional gap.
- **NOT required before the synthetic measurement batch** this contract
  unblocks. The batch drives the measurement path, which already reaches the
  fixed shared parser.

**Owner:** TBD. **Sequence:** after the batch clears, not folded into the
narrow parser slice. Mirror this entry in `implementation_plan.md` as a queued
follow-up so it is not lost once the batch completes.
