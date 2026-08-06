import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { ReportThreadDetailRead, ReportThreadRead, SavedAgentTeamSummaryRead } from "../../types/api";
import type { ReportScopeMetadataRead } from "../../types/tradeReview";
import ReportDetail from "./ReportDetail";

afterEach(cleanup);

const syntheticScope: ReportScopeMetadataRead = {
  review_account: null,
  portfolio_context_scope: {
    scope_reference: "synthetic-scope",
    scope_mode: "unavailable",
    display_label: "Synthetic saved scope",
    selection_mode: null,
    context_reference: null,
    included_account_labels: [],
    excluded_account_labels: [],
    account_level_feasibility_evaluated: false,
    account_level_feasibility_label: "Not evaluated",
    caveat_codes: [],
  },
  scope_summary_label: "Synthetic saved scope",
  account_level_feasibility_evaluated: false,
  scope_caveat_codes: ["policy_scope_not_reviewed"],
};

const syntheticLegacySummary: SavedAgentTeamSummaryRead = {
  run_status: "failed",
  provider_mode: "synthetic-only",
  report_generated_at: null,
  role_summaries: [],
  warning_codes: ["synthetic-warning"],
  report_status: "agent_unavailable",
  final_synthesis_markdown: null,
  final_synthesis_authored_by: null,
  evidence_schema_version: null,
  evidence_references: [],
};

const selectedThread: ReportThreadRead = {
  id: "synthetic-report",
  user_id: "synthetic-user",
  account_id: null,
  title: "Synthetic saved report",
  report_type: "saved_review_artifact",
  status: "completed",
  created_at: "2026-01-01T00:00:00Z",
  updated_at: "2026-01-01T00:00:00Z",
  deleted_at: null,
  scope_metadata: syntheticScope,
  agent_summary: syntheticLegacySummary,
  public_evidence_attribution: null,
  projected_role_section_coverage: null,
};

function detailWithRetryEligibility(
  agent_team_retry_eligible: boolean | null,
): ReportThreadDetailRead {
  return {
    ...selectedThread,
    messages: [],
    agent_team_report: { role_sections: [] },
    agent_team_retry_eligible,
  };
}

function renderDetail(agent_team_retry_eligible: boolean | null) {
  return render(
    <ReportDetail
      selectedThread={selectedThread}
      detail={detailWithRetryEligibility(agent_team_retry_eligible)}
      status="success"
      error={null}
      onRetry={() => undefined}
      isGenerating={false}
      generateError={null}
      onGenerate={() => undefined}
    />,
  );
}

function expectNeutralZeroSectionNote() {
  const noteText = screen
    .getAllByRole("note")
    .map((note) => note.textContent ?? "")
    .join("\n");

  expect(noteText).toContain("No analyst sections are available for this report.");
  expect(noteText).not.toContain("synthetic-warning");
  expect(noteText).not.toContain("synthetic-only");
}

describe("ReportDetail retry eligibility", () => {
  it("renders one enabled retry action only for backend true", () => {
    renderDetail(true);

    const retryActions = screen.getAllByRole("button", { name: "Try again" });
    expect(retryActions).toHaveLength(1);
    expect(retryActions[0]).toMatchObject({ disabled: false });
    expectNeutralZeroSectionNote();
  });

  it.each([false, null])("omits retry when backend eligibility is %s", (eligibility) => {
    renderDetail(eligibility);

    expect(screen.queryByRole("button", { name: "Try again" })).toBeNull();
    expectNeutralZeroSectionNote();
  });
});

describe("ReportDetail saved-scope disclosures", () => {
  it("renders the approved policy note without exposing its internal marker", () => {
    renderDetail(null);

    const approvedNote = "Public news and Market Mood are not sourced for this report.";
    expect(screen.getByText(approvedNote)).toBeTruthy();
    expect(document.body.innerHTML).not.toContain("policy_scope_not_reviewed");
  });
});
