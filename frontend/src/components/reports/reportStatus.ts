/** Display helpers for the Reports reader/list.
 *
 * P36-T7 removed visible report-state vocabulary from the reader/list. Analyst
 * content is rendered only from `agent_team_report.role_sections`; the only
 * card-level availability hint is the backend-owned projected-section coverage
 * field below.
 */
import type { ReportThreadRead } from "../../types/api";

/**
 * Plain-language coverage hint for the LIBRARY CARD only.
 *
 * The counts are backend-owned and derive only from the frozen reader
 * projection (`AgentTeamReportRead.role_sections`) for the saved artifact.
 * Never synthesize card coverage from `agent_summary`, `role_summaries`, or
 * role status audit fields.
 *
 * Never render this in the reader.
 */
export function coverageHint(thread: ReportThreadRead): string | null {
  const coverage = thread.projected_role_section_coverage;
  if (!coverage || coverage.total_role_section_count === 0) return null;
  if (coverage.rendered_role_section_count <= 0) return "No sections available";
  if (coverage.rendered_role_section_count < coverage.total_role_section_count) {
    return "Some sections available";
  }
  return "All sections available";
}

/** Friendly display labels for the saved `report_type` identifier. The raw
 *  value is a backend enum-style string ("trade_review",
 *  "saved_review_artifact") and must never reach the reader as-is. */
const REPORT_TYPE_LABELS: Record<string, string> = {
  trade_review: "Trade review",
  portfolio_report: "Portfolio report",
  saved_review_artifact: "Saved review",
};

/** Friendly label for a saved report type. Unmapped types fall back to
 *  humanizeCode so nothing renders as raw snake_case. */
export function reportTypeLabel(reportType: string): string {
  return REPORT_TYPE_LABELS[reportType] ?? humanizeCode(reportType);
}

/** Whether a saved report matches a free-text query (title + report type only —
 *  both are display-safe saved fields; no inference, no private data). */
export function matchesQuery(thread: ReportThreadRead, query: string): boolean {
  const q = query.trim().toLowerCase();
  if (q === "") return true;
  return (
    thread.title.toLowerCase().includes(q) ||
    thread.report_type.toLowerCase().includes(q)
  );
}

/** Friendly display labels for backend-owned scope-note / caveat / warning codes
 *  (P31A-T3). Static presentation copy over existing reviewed code fields only —
 *  no new evidence, freshness, actionability, feasibility, or status semantics.
 *  P36-T7: the raw code is no longer surfaced on the reader (it was reader-facing
 *  via `title`). Wording approved by Codex B (P31A-T2) and Claude B
 *  pre-implementation review. */
const SCOPE_NOTE_LABELS: Record<string, string> = {
  buying_power_display_only: "Broker capacity label is context only; not a feasibility input",
  account_level_feasibility_not_evaluated: "Account-level feasibility not evaluated",
  current_position_truth_unstable: "Current positions not confirmed",
  cash_collateral_not_fully_modeled: "Collateral not fully modeled",
  cash_collateral_policy_not_reviewed: "Cash-collateral policy not reviewed",
  review_account_scope_membership_unknown: "Account scope membership not confirmed",
  selected_context_scope: "Specific saved portfolio context",
  public_evidence_roles_skipped: "Public analyst roles not run",
  policy_scope_not_reviewed: "Public news and Market Mood are not sourced for this report.",
};

/** Friendly label for a scope-note / caveat / warning code. Unmapped codes fall
 *  back to humanizeCode so nothing renders as raw snake_case on the golden path. */
export function scopeNoteLabel(code: string): string {
  return SCOPE_NOTE_LABELS[code] ?? humanizeCode(code);
}

/** Turn a snake/kebab code into a readable phrase for display. Display-only,
 *  and the last line of defence against a raw identifier reaching the reader. */
export function humanizeCode(code: string): string {
  const spaced = code.replace(/[_-]+/g, " ").trim();
  if (!spaced) return code;
  return spaced.charAt(0).toUpperCase() + spaced.slice(1);
}
