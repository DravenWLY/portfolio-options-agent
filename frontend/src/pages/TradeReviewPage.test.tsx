import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import TradeReviewPage from "./TradeReviewPage";
import type {
  DeterministicEvidenceLabel,
  ReportThreadDetailRead,
  ReportThreadRead,
  SavedReviewArtifactRead,
  SpecialistAnalysisNotice,
  SpecialistAnalysisState,
} from "../types/api";
import type { TradeReviewWorkspaceRead } from "../types/tradeReview";

const mockPreview = vi.hoisted(() => vi.fn());
const mockPortfolioPreview = vi.hoisted(() => vi.fn());
const mockSaveReviewSnapshot = vi.hoisted(() => vi.fn());
const mockListReportThreads = vi.hoisted(() => vi.fn());
const mockGenerateAgentTeamReport = vi.hoisted(() => vi.fn());
const mockGetReportThread = vi.hoisted(() => vi.fn());
const mockSubmissionKind = vi.hoisted(() => ({ current: "synthetic" as "synthetic" | "portfolio" }));

vi.mock("../api/tradeReviews", () => ({
  tradeReviewsApi: {
    portfolioPreview: mockPortfolioPreview,
    preview: mockPreview,
  },
}));
vi.mock("../api/reports", () => ({
  saveReviewSnapshotFromTradeReview: mockSaveReviewSnapshot,
  listReportThreads: mockListReportThreads,
  generateAgentTeamReport: mockGenerateAgentTeamReport,
  getReportThread: mockGetReportThread,
}));
vi.mock("../context/useAccountContext", () => ({
  useAccountContext: () => ({
    selectedUser: { id: "user-1" },
    selectedAccount: null,
    setSelectedUser: vi.fn(),
    setSelectedAccount: vi.fn(),
  }),
}));
vi.mock("../components/trade-review/TradeReviewForm", () => ({
  default: ({ onSubmit, busy }: { onSubmit: (submission: unknown) => void; busy: boolean }) => (
    <button
      type="button"
      disabled={busy}
      onClick={() => onSubmit({ kind: mockSubmissionKind.current, payload: {} })}
    >
      Generate analysis
    </button>
  ),
}));
vi.mock("../components/trade-review/TradeReviewResults", () => ({
  default: () => <div>Deterministic review rendered</div>,
}));
vi.mock("../components/reports/ReportDetail", () => ({
  default: () => <div>Saved report reader</div>,
}));

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
  mockSubmissionKind.current = "synthetic";
});

const deterministicResult = {
  saved_review_source_reference: "review-source-1",
  supported_flow: "cash_secured_put",
  trade_intent_summary: { symbol: "XYZ", underlying_symbol: null },
} as unknown as TradeReviewWorkspaceRead;

const savedArtifact = {
  status: "saved",
  report: {
    title: "Trade review · cash secured put · XYZ",
    report_type: "saved_review_artifact",
    created_at: "2026-08-15T12:00:00Z",
  },
  specialist_analysis_state: "unavailable",
  specialist_analysis_notice: "Specialist analysis did not complete.",
  deterministic_evidence_label: "Deterministic evidence only",
} as unknown as SavedReviewArtifactRead;

const pendingSavedArtifact = {
  ...savedArtifact,
  specialist_analysis_state: "pending",
  specialist_analysis_notice: null,
  deterministic_evidence_label: "Deterministic evidence only",
} as unknown as SavedReviewArtifactRead;

const reportThread = {
  id: "thread-1",
  title: savedArtifact.report.title,
  report_type: savedArtifact.report.report_type,
  created_at: savedArtifact.report.created_at,
} as unknown as ReportThreadRead;

function detailForProjection(
  state: SpecialistAnalysisState | null,
  notice: SpecialistAnalysisNotice | null,
  deterministicEvidenceLabel: DeterministicEvidenceLabel | null,
): ReportThreadDetailRead {
  return {
    ...reportThread,
    specialist_analysis_state: state,
    specialist_analysis_notice: notice,
    deterministic_evidence_label: deterministicEvidenceLabel,
    messages: [],
    agent_team_report: null,
    agent_team_retry_eligible: null,
  } as unknown as ReportThreadDetailRead;
}

describe("TradeReviewPage deterministic-only states", () => {
  it("marks a synthetic preview as deterministic evidence only", async () => {
    mockPreview.mockResolvedValue(deterministicResult);

    render(<TradeReviewPage />);
    fireEvent.click(screen.getByRole("button", { name: "Generate analysis" }));

    expect(await screen.findByText("Deterministic review rendered")).toBeTruthy();
    expect(screen.getByText("Deterministic evidence only")).toBeTruthy();
    expect(mockPreview).toHaveBeenCalledWith({});
    expect(mockPortfolioPreview).not.toHaveBeenCalled();
    expect(mockSaveReviewSnapshot).not.toHaveBeenCalled();
    expect(mockGenerateAgentTeamReport).not.toHaveBeenCalled();
    expect(screen.queryByText("Saved report reader")).toBeNull();

    const states = Array.from(
      screen.getByRole("list", { name: "Analysis stages" }).querySelectorAll("li"),
    ).map((item) => item.getAttribute("data-state"));
    expect(states).toEqual(["complete", "pending", "pending", "pending"]);
  });

  it("keeps deterministic results and avoids a report when Agent Team analysis fails", async () => {
    mockSubmissionKind.current = "portfolio";
    mockPortfolioPreview.mockResolvedValue(deterministicResult);
    mockSaveReviewSnapshot.mockResolvedValue(savedArtifact);
    mockListReportThreads.mockResolvedValue([reportThread]);
    mockGenerateAgentTeamReport.mockRejectedValue(new Error("provider details"));

    render(<TradeReviewPage />);
    fireEvent.click(screen.getByRole("button", { name: "Generate analysis" }));

    expect(await screen.findByText("Deterministic review rendered")).toBeTruthy();
    expect(await screen.findByText("Deterministic evidence only")).toBeTruthy();
    expect(screen.getAllByText("Specialist analysis did not complete.")).toHaveLength(1);
    expect(screen.getByRole("alert").textContent).toContain("Agent Team analysis did not complete");
    expect(screen.queryByText("Saved report reader")).toBeNull();
    expect(mockGetReportThread).not.toHaveBeenCalled();
    expect(screen.getByText("Deterministic review rendered")).toBeTruthy();
  });

  it.each([
    {
      name: "available",
      state: "available" as SpecialistAnalysisState,
      notice: null,
      label: null,
      expectedStates: ["complete", "complete", "complete", "complete"],
    },
    {
      name: "pending",
      state: "pending" as SpecialistAnalysisState,
      notice: null,
      label: "Deterministic evidence only" as DeterministicEvidenceLabel,
      expectedStates: ["complete", "complete", "current", "pending"],
    },
    {
      name: "limited",
      state: "limited" as SpecialistAnalysisState,
      notice: "Specialist analysis was limited by the available evidence." as SpecialistAnalysisNotice,
      label: "Deterministic evidence only" as DeterministicEvidenceLabel,
      expectedStates: ["complete", "complete", "pending", "pending"],
    },
    {
      name: "unavailable",
      state: "unavailable" as SpecialistAnalysisState,
      notice: "Specialist analysis unavailable." as SpecialistAnalysisNotice,
      label: "Deterministic evidence only" as DeterministicEvidenceLabel,
      expectedStates: ["complete", "complete", "pending", "pending"],
    },
    {
      name: "null",
      state: null,
      notice: null,
      label: null,
      expectedStates: ["complete", "complete", "pending", "pending"],
    },
  ])(
    "uses the final backend specialist projection for $name",
    async ({ state, notice, label, expectedStates }) => {
      mockSubmissionKind.current = "portfolio";
      mockPortfolioPreview.mockResolvedValue(deterministicResult);
      mockSaveReviewSnapshot.mockResolvedValue(pendingSavedArtifact);
      mockListReportThreads.mockResolvedValue([reportThread]);
      mockGenerateAgentTeamReport.mockResolvedValue({
        ...pendingSavedArtifact,
        specialist_analysis_state: state,
        specialist_analysis_notice: notice,
        deterministic_evidence_label: label,
      });
      mockGetReportThread.mockResolvedValue(detailForProjection(state, notice, label));

      render(<TradeReviewPage />);
      fireEvent.click(screen.getByRole("button", { name: "Generate analysis" }));

      expect(await screen.findByText("Deterministic review rendered")).toBeTruthy();
      await waitFor(() => expect(mockGetReportThread).toHaveBeenCalledWith("user-1", "thread-1"));

      if (state === "available") {
        expect(await screen.findByText("Saved report reader")).toBeTruthy();
      } else {
        expect(screen.queryByText("Saved report reader")).toBeNull();
      }

      if (notice) {
        expect(screen.getAllByText(notice)).toHaveLength(1);
        expect(screen.getByText(label as string)).toBeTruthy();
      } else {
        expect(screen.queryByText("Specialist analysis unavailable.")).toBeNull();
        expect(screen.queryByText("Specialist analysis was limited by the available evidence.")).toBeNull();
      }

      if (state === "pending") {
        expect(screen.getByText("The Agent Team analysis is still in progress.")).toBeTruthy();
      }

      if (state === null) {
        expect(screen.queryByText("Deterministic evidence only")).toBeNull();
      }

      const states = Array.from(
        screen.getByRole("list", { name: "Analysis stages" }).querySelectorAll("li"),
      ).map((item) => item.getAttribute("data-state"));
      expect(states).toEqual(expectedStates);
    },
  );

  it("does not show a stale saved-artifact notice while generation is in progress", async () => {
    mockSubmissionKind.current = "portfolio";
    mockPortfolioPreview.mockResolvedValue(deterministicResult);
    mockSaveReviewSnapshot.mockResolvedValue(savedArtifact);
    mockListReportThreads.mockResolvedValue([reportThread]);
    mockGenerateAgentTeamReport.mockImplementation(() => new Promise<SavedReviewArtifactRead>(() => {}));

    render(<TradeReviewPage />);
    fireEvent.click(screen.getByRole("button", { name: "Generate analysis" }));

    expect(await screen.findByText(/The Agent Team is analyzing the saved evidence/)).toBeTruthy();
    expect(screen.queryByText("Specialist analysis did not complete.")).toBeNull();
    const states = Array.from(
      screen.getByRole("list", { name: "Analysis stages" }).querySelectorAll("li"),
    ).map((item) => item.getAttribute("data-state"));
    expect(states).toEqual(["complete", "complete", "current", "pending"]);
  });
});
