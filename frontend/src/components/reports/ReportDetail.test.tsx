import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type {
  AgentTeamReportCalculatedFiguresRead,
  ReportThreadDetailRead,
  ReportThreadRead,
  SavedAgentTeamSummaryRead,
} from "../../types/api";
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
  specialist_analysis_state: null,
  specialist_analysis_notice: null,
  deterministic_evidence_label: null,
};

function detailWithRetryEligibility(
  agent_team_retry_eligible: boolean | null,
  calculated_figures: AgentTeamReportCalculatedFiguresRead | null = null,
): ReportThreadDetailRead {
  return {
    ...selectedThread,
    messages: [],
    agent_team_report: { role_sections: [], calculated_figures },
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

function renderDetailWithFigures(section_markdown: string, figure_row_count: number) {
  return render(
    <ReportDetail
      selectedThread={selectedThread}
      detail={{
        ...detailWithRetryEligibility(null),
        agent_team_report: {
          role_sections: [],
          calculated_figures: { section_markdown, figure_row_count },
        },
      }}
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

describe("ReportDetail calculated figures", () => {
  it("renders the frozen explanation and keeps the long table collapsed until requested", () => {
    renderDetailWithFigures(
      [
        "## Calculated figures",
        "Every figure below was calculated from the evidence frozen for this review. Both the value and its description are fixed by the system; no analyst model produced or described them.",
        "",
        "| Calculation | Figure | Value |",
        "| --- | --- | ---: |",
        "| Exposure change | Stock / ETF before | $1,000.00 |",
        "| Exposure change | Stock / ETF after | $1,250.00 |",
      ].join("\n"),
      2,
    );

    expect(screen.getByRole("heading", { name: "Calculated figures" })).toBeTruthy();
    expect(screen.getByText("Every figure below was calculated from the evidence frozen for this review. Both the value and its description are fixed by the system; no analyst model produced or described them.")).toBeTruthy();
    expect(screen.getAllByText("2 rows")).toHaveLength(2);
    const details = screen.getByText("View calculated figures").closest("details");
    expect(details?.hasAttribute("open")).toBe(false);
    expect(details?.className).toContain("mp-disclosure");
    expect(details?.querySelector(".mp-disclosure-chevron")).toBeTruthy();

    screen.getByText("View calculated figures").click();

    expect(screen.getByRole("table")).toBeTruthy();
    const tableRegion = screen.getByRole("table").parentElement;
    expect(tableRegion?.getAttribute("role")).toBe("region");
    expect(tableRegion?.getAttribute("style") ?? "").not.toContain("outline: none");
    expect(screen.getByRole("cell", { name: "$1,250.00" })).toBeTruthy();
    expect(screen.getByRole("columnheader", { name: "Calculation" })).toBeTruthy();
  });

  it("renders the backend empty sentence as a neutral section without a table", () => {
    renderDetailWithFigures(
      "## Calculated figures\nNo calculated figures were available from the evidence frozen for this review.",
      0,
    );

    expect(screen.getByRole("heading", { name: "Calculated figures" })).toBeTruthy();
    expect(screen.getByText("No calculated figures were available from the evidence frozen for this review.")).toBeTruthy();
    expect(screen.queryByRole("table")).toBeNull();
    expect(document.body.textContent).not.toContain("error");
  });

  it("keeps script-shaped cell text inert", () => {
    renderDetailWithFigures(
      [
        "## Calculated figures",
        "Every figure below was calculated from the evidence frozen for this review. Both the value and its description are fixed by the system; no analyst model produced or described them.",
        "",
        "| Calculation | Figure | Value |",
        "| --- | --- | ---: |",
        "| Frozen output | <script>alert(1)</script> | 1.00 |",
      ].join("\n"),
      1,
    );

    screen.getByText("View calculated figures").click();

    expect(screen.getByText("<script>alert(1)</script>")).toBeTruthy();
    expect(document.querySelector("script")).toBeNull();
  });

  it("renders the backend-provided table headers without replacement labels", () => {
    renderDetailWithFigures(
      [
        "## Calculated figures",
        "Every figure below was calculated from the evidence frozen for this review. Both the value and its description are fixed by the system; no analyst model produced or described them.",
        "",
        "| Measure | Instance | Result |",
        "| :--- | ---: | :---: |",
        "| Exposure | Before | $1.00 |",
      ].join("\n"),
      1,
    );

    screen.getByText("View calculated figures").click();

    expect(screen.getByRole("columnheader", { name: "Measure" })).toBeTruthy();
    expect(screen.getByRole("columnheader", { name: "Instance" })).toBeTruthy();
    expect(screen.getByRole("columnheader", { name: "Result" })).toBeTruthy();
    expect(screen.queryByRole("columnheader", { name: "Calculation" })).toBeNull();
  });

  it.each([
    {
      name: "heading",
      sectionMarkdown: [
        "## Frozen figures",
        "Every figure below was calculated from the evidence frozen for this review. Both the value and its description are fixed by the system; no analyst model produced or described them.",
        "",
        "| Calculation | Figure | Value |",
        "| --- | --- | ---: |",
        "| Exposure | Before | $1.00 |",
      ].join("\n"),
      hiddenText: "Frozen figures",
      figureRowCount: 1,
    },
    {
      name: "introduction",
      sectionMarkdown: [
        "## Calculated figures",
        "Every figure below was calculated from frozen evidence.",
        "",
        "| Calculation | Figure | Value |",
        "| --- | --- | ---: |",
        "| Exposure | Before | $1.00 |",
      ].join("\n"),
      hiddenText: "Every figure below was calculated from frozen evidence.",
      figureRowCount: 1,
    },
    {
      name: "empty sentence",
      sectionMarkdown: "## Calculated figures\nNo calculated figures were available.",
      hiddenText: "No calculated figures were available.",
      figureRowCount: 0,
    },
  ])("fails closed for a mismatched backend $name", ({ sectionMarkdown, hiddenText, figureRowCount }) => {
    renderDetailWithFigures(sectionMarkdown, figureRowCount);

    expect(screen.getByText("Calculated figures are unavailable for this report.")).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Calculated figures unavailable" })).toBeTruthy();
    expect(screen.queryByRole("table")).toBeNull();
    expect(screen.queryByText(hiddenText)).toBeNull();
  });

  it("fails closed without rendering a partial table for a malformed row", () => {
    renderDetailWithFigures(
      [
        "## Calculated figures",
        "Every figure below was calculated from the evidence frozen for this review. Both the value and its description are fixed by the system; no analyst model produced or described them.",
        "",
        "| Calculation | Figure | Value |",
        "| --- | --- | ---: |",
        "| Valid row | Before | $1.00 |",
        "| Malformed row | After | $2.00 | unexpected cell |",
      ].join("\n"),
      2,
    );

    expect(screen.getByText("Calculated figures are unavailable for this report.")).toBeTruthy();
    expect(screen.queryByRole("table")).toBeNull();
    expect(screen.queryByText("Valid row")).toBeNull();
    expect(screen.queryByText("Malformed row")).toBeNull();
  });

  it("fails closed without rendering rows when the backend count does not match", () => {
    renderDetailWithFigures(
      [
        "## Calculated figures",
        "Every figure below was calculated from the evidence frozen for this review. Both the value and its description are fixed by the system; no analyst model produced or described them.",
        "",
        "| Calculation | Figure | Value |",
        "| --- | --- | ---: |",
        "| Exposure change | Before | $1.00 |",
        "| Exposure change | After | $2.00 |",
      ].join("\n"),
      1,
    );

    expect(screen.getByText("Calculated figures are unavailable for this report.")).toBeTruthy();
    expect(screen.queryByRole("table")).toBeNull();
    expect(screen.queryByText("$1.00")).toBeNull();
    expect(screen.queryByText("$2.00")).toBeNull();
  });
});
