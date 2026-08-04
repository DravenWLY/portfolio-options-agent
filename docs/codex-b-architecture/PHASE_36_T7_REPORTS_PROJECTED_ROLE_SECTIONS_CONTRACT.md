# P36-T7 Reports Projected Role Sections Contract

Status: approved by Claude G with required synthesis and HTML-containment
conditions. The additive list-read coverage field and frozen detail projection
landed at `50287e7`; the temporary Codex F frontend handoff is clear.

## Ownership

- Codex B owns this contract and the architecture-level boundary review.
- Codex C owns the additive report-detail API implementation and its backend
  tests.
- Codex F owns the Reports reader implementation under a temporary,
  founder-approved reassignment from Claude A.
- Claude B owns the visible-surface, accessibility, and lightweight UI safety
  review.

An uncommitted implementation candidate exists from a prior routing error. It
must be adopted, revised, or replaced by the named owners; Codex B does not
commit or continue its implementation.

## Decision

The reader-facing Reports page must render the existing frozen
`AgentTeamReportRead.role_sections` projection. It must not render analyst
prose, evidence references, warning codes, provider status, or tool-run audit
material from the older `SavedAgentTeamSummaryRead` model.

This follows a surface check of the founder-read report: the quoted reader
text was produced by the archived live-report Markdown export, which is built
from `AgentTeamReportRead`. The React Reports page is a separate older surface
that currently reads `agent_summary` directly. The two surfaces must use the
same projected role sections before evidence breadth or numeric-provenance
work proceeds.

## Read Contract

`GET /users/{user_id}/reports/{thread_id}` gains one additive nullable field:

```python
agent_team_report: AgentTeamReportRead | None
```

The route constructs this field only from the thread's frozen saved-review
artifact through `AgentTeamReportRead.from_saved_review_artifact`. It performs
no provider, source, selector, account, or current-state lookup. Existing
response fields remain unchanged for API compatibility.

### Retry Eligibility (Additive Detail Read)

`GET /users/{user_id}/reports/{thread_id}` also gains this additive nullable
field:

```python
agent_team_retry_eligible: bool | None
```

It is a backend-owned, lossy permission signal for the existing manual
generation action. `true` is permitted only when the frozen artifact records a
legitimate pre-provider failure: a prior Agent Team attempt is classified as
provider-unavailable and carries no frozen tool-run/provider-run record. It is
`false` for a completed report, a safety or validation withhold, an
actionability/deterministic gate result, any artifact with a frozen tool run,
an unattempted source snapshot, and every other known non-retry state. It is
`null` when there is no frozen saved artifact or the historical artifact cannot
be evaluated safely. The frontend treats `null` as `false`.

The field contains no failure reason, provider detail, run state, warning code,
role status, source reference, or report prose. It is computed solely from the
frozen saved artifact during the detail read and must trigger no provider,
source, selector, account, generation, or current-state work.

Reader behavior is limited to the following:

- a `true` value may enable the existing manual retry control;
- `false` or `null` must not enable a retry control;
- the reader must never derive eligibility from `agent_summary`, run/provider
  fields, role statuses, unavailable reasons, warnings, or audit material;
- any neutral zero-section copy remains generic and must not name the withheld
  reason or expose a status/debug wall.

## Library Card Coverage Parity (Additive Proposal)

Do not allow the Reports-library card to infer reader coverage from
`agent_summary.role_summaries`. A role can be completed in that raw audit model
while its frozen reader projection is empty, making "All sections completed" a
false reader-facing claim.

Add this nullable, frozen-only field to the list read model (`ReportThreadRead`):

```python
projected_role_section_coverage: ProjectedRoleSectionCoverageRead | None

class ProjectedRoleSectionCoverageRead(BaseModel):
    rendered_role_section_count: int = Field(ge=0)
    total_role_section_count: int = Field(ge=0)
```

Both counts derive only from `AgentTeamReportRead.role_sections` for the same
frozen artifact that supplies the detail projection: `total` is the number of
projected role sections and `rendered` is the number with non-empty
`section_markdown`. The field is `null` when no frozen Agent Team projection
exists. It contains no role names, statuses, warnings, references, raw
summaries, provider data, or report prose.

The library card uses these two counts exclusively for a plain-language hint:
no hint when the field is null or total is zero; otherwise "No sections
available", "Some sections available", or "All sections available". This is
an additive list-read contract only; it authorizes neither a new route nor a
second reader-content projection. Codex F must consume this reviewed backend
field and must not synthesize coverage from `agent_summary` client-side.

`agent_team_report` is the only analyst-content source for the React Reports
reader. The frontend mirrors only the existing safe read types it needs:

- `AgentTeamReportRead.role_sections`
- each section's `role_name`, `display_name`, `role_status`, and
  `section_markdown`

The frontend must not mirror or consume role-level `warning_codes`,
`evidence_references`, `unavailable_reason`, `provider_status`, raw role
summaries, or `tool_run_artifact` for reader-facing analyst content.

## Reader Projection Rule

For each projected role section:

- render `section_markdown` exactly as the frozen reader projection supplies
  it, using presentation-only Markdown formatting;
- when `section_markdown` is empty or absent, render no placeholder, status
  wall, warning, debug panel, or fallback prose;
- do not fall back to `summary_markdown`, `live_report_markdown`, or any
  deterministic/audit field from `agent_summary`.

The page must remove the reader-facing `ToolMediatedEvidence` surface. It is
audit material, not report content. The frozen artifact remains unchanged and
continues to support validation, export, and permitted internal audit paths.

The reader page omits final synthesis in this slice. It must not render the
legacy `final_synthesis_markdown` path or a deterministic fallback in its
place. A later slice may render `AgentTeamReportRead.final_synthesis` only
after a separately reviewed decision. This avoids a split reader surface with
projected analyst sections alongside advice-adjacent legacy content.

`section_markdown` is untrusted model-derived text at the browser boundary.
The frontend renders it through a Markdown/prose renderer with raw HTML
disabled. The renderer must not use `dangerouslySetInnerHTML`, HTML passthrough,
or client-side sanitization/scrubbing. It inherits text safety from the Track 1
backend projection; this preserves one authoritative content projection for
both export and browser surfaces.

## Safety And Compatibility

- No persistence, artifact schema, generation, provider, source, gate,
  threshold, prompt, or frontend financial-calculation change is authorized.
- No new route is authorized. This is a backward-compatible field on the
  existing detail route.
- Historical artifacts use the current `AgentTeamReportRead` historical
  projection rules; they are never backfilled or recomposed from current
  sources.
- Reader rendering must not add execution, recommendation, sizing, target, or
  other advice-shaped affordances.
- The UI may not expose internal codes, debug labels, raw provider/source
  references, identifiers, URLs, prompts, payloads, or account data.

## Required Verification

Implementation must prove, using synthetic fixtures only:

1. the detail route returns the additive projection from a frozen artifact and
   performs zero source/provider calls;
2. a React role with projected accepted analysis displays that section and not
   legacy summary content;
3. an empty projected role section displays no status wall or fallback text;
4. the Reports page no longer renders `ToolMediatedEvidence`;
5. legacy detail fields remain compatible for clients that do not consume the
   new projection;
6. the full local stack, not a route shell, serves the data-backed Reports
   page with synthetic data and the projected sections visible.
7. embedded HTML or script-shaped content in `section_markdown` renders inert
   text and cannot create an element, execute, or alter the page structure;
8. the synthesis area renders no legacy summary or deterministic fallback
   content.
9. retry eligibility remains a backend-owned three-conjunct permission, not a
   `run_status == "failed"` shortcut: a provider-unavailable attempt with no
   frozen tool-run/provider-run record may enable retry, while a validation or
   safety withhold with the same failed run status must not. Do not extend
   eligibility to another recoverable state without a new contract and safety
   review: the `false`/`null` complement must remain heterogeneous rather than
   becoming a reader-visible proxy for a withheld outcome. The neutral
   zero-section treatment, including its non-alarm glyph and tone, is required
   behavior rather than visual polish; it must not recreate that inference
   through styling.

### Open Verification Gap: Frontend Test Infrastructure

There is currently no frontend test runner or test script in `package.json`.
The required frontend interaction assertion for item 9 is therefore **open**,
not satisfied by the existing backend tests or synthetic full-stack smoke.
Those checks remain useful: the backend tests protect the origin classifier and
the smoke verifies the current strict-identity binding. They do not substitute
for a frontend automated test.

Owner: Codex F, under its temporary frontend ownership for this slice. A
separate, reviewed frontend-test-infrastructure task must add the smallest
appropriate runner and prove that retry is visible only for `true`, never for
`false` or `null`, without inferring state from legacy audit fields. It must not
be bundled into the Reports reader checkpoint.

Before implementation, Claude G reviews this boundary for audit-vocabulary,
privacy, and advice-surface containment. Frontend implementation follows
`.claude/skills/frontend-design/SKILL.md` and
`.claude/skills/finance-dashboard-ux-review/SKILL.md`.

## Stop Condition

If the detail route cannot derive the projection solely from its frozen saved
artifact, or if the React page needs a field outside this contract to render a
role section, stop and return the smallest additive read-contract proposal for
review. Do not restore the legacy raw-summary fallback.
