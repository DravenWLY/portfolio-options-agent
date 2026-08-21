import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import TradeReviewPage from "./TradeReviewPage";
import { ApiRequestError } from "../api/client";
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
const mockPrepareReportEvidence = vi.hoisted(() => vi.fn());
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
  prepareReportEvidence: mockPrepareReportEvidence,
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
    expect(mockPrepareReportEvidence).not.toHaveBeenCalled();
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
    mockPrepareReportEvidence.mockResolvedValue({ readiness: "ready" });
    mockGenerateAgentTeamReport.mockRejectedValue(new Error("provider details"));

    render(<TradeReviewPage />);
    fireEvent.click(screen.getByRole("button", { name: "Generate analysis" }));

    expect(await screen.findByText("Deterministic review rendered")).toBeTruthy();
    expect(await screen.findByText("Deterministic evidence only")).toBeTruthy();
    expect(screen.getAllByText("Specialist analysis did not complete.")).toHaveLength(1);
    expect(screen.getByRole("alert").textContent).toContain("Agent Team analysis did not complete");
    expect(screen.queryByText("Saved report reader")).toBeNull();
    expect(mockGetReportThread).not.toHaveBeenCalled();
    expect(mockPrepareReportEvidence).toHaveBeenCalledWith("user-1", "thread-1");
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
      mockPrepareReportEvidence.mockResolvedValue({ readiness: "ready" });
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
      expect(mockPrepareReportEvidence.mock.invocationCallOrder[0]).toBeLessThan(
        mockGenerateAgentTeamReport.mock.invocationCallOrder[0],
      );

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
        // Fail closed: no backend label, but the screen is deterministic-only.
        expect(screen.getByText("Deterministic evidence only")).toBeTruthy();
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
    mockPrepareReportEvidence.mockResolvedValue({ readiness: "ready" });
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

  // P36-A1-LABEL: three failure returns sit between setData(deterministic) and any
  // backend specialist projection. Each renders the full results panel, so each
  // must still say the figures are deterministic-only.
  describe("fails closed on the label for every pre-projection failure", () => {
    it("labels a review that cannot be saved for analysis", async () => {
      mockSubmissionKind.current = "portfolio";
      mockPortfolioPreview.mockResolvedValue({
        ...deterministicResult,
        saved_review_source_reference: null,
      });

      render(<TradeReviewPage />);
      fireEvent.click(screen.getByRole("button", { name: "Generate analysis" }));

      expect(await screen.findByText("Deterministic review rendered")).toBeTruthy();
      expect(screen.getByText("Deterministic evidence only")).toBeTruthy();
      expect(mockSaveReviewSnapshot).not.toHaveBeenCalled();
      expect(screen.getByRole("alert").textContent).toContain(
        "it could not be saved for Agent Team analysis",
      );
    });

    it("labels a review whose snapshot save throws", async () => {
      mockSubmissionKind.current = "portfolio";
      mockPortfolioPreview.mockResolvedValue(deterministicResult);
      mockSaveReviewSnapshot.mockRejectedValue(new Error("storage details"));

      render(<TradeReviewPage />);
      fireEvent.click(screen.getByRole("button", { name: "Generate analysis" }));

      expect(await screen.findByText("Deterministic review rendered")).toBeTruthy();
      expect(await screen.findByText("Deterministic evidence only")).toBeTruthy();
      expect(mockListReportThreads).not.toHaveBeenCalled();
      expect(screen.getByRole("alert").textContent).toContain(
        "the evidence snapshot could not be saved",
      );
    });

    it("labels a review whose snapshot does not reach saved status", async () => {
      mockSubmissionKind.current = "portfolio";
      mockPortfolioPreview.mockResolvedValue(deterministicResult);
      mockSaveReviewSnapshot.mockResolvedValue({ ...savedArtifact, status: "rejected" });

      render(<TradeReviewPage />);
      fireEvent.click(screen.getByRole("button", { name: "Generate analysis" }));

      expect(await screen.findByText("Deterministic review rendered")).toBeTruthy();
      expect(await screen.findByText("Deterministic evidence only")).toBeTruthy();
      expect(mockListReportThreads).not.toHaveBeenCalled();
      expect(screen.getByRole("alert").textContent).toContain(
        "its evidence snapshot was not saved",
      );
    });

    it("offers resubmission when the deterministic review itself failed", async () => {
      mockPreview.mockRejectedValue(new Error("upstream details"));

      render(<TradeReviewPage />);
      fireEvent.click(screen.getByRole("button", { name: "Generate analysis" }));

      const alert = await screen.findByRole("alert");
      expect(alert.textContent).toContain("Adjust the inputs and submit again");
      expect(screen.queryByText("Deterministic review rendered")).toBeNull();
      expect(screen.queryByText("Deterministic evidence only")).toBeNull();
    });

    it("offers resubmission on a pre-projection failure, which saved nothing", async () => {
      mockSubmissionKind.current = "portfolio";
      mockPortfolioPreview.mockResolvedValue(deterministicResult);
      mockSaveReviewSnapshot.mockRejectedValue(new Error("storage details"));

      render(<TradeReviewPage />);
      fireEvent.click(screen.getByRole("button", { name: "Generate analysis" }));

      const alert = await screen.findByRole("alert");
      expect(alert.textContent).toContain("submit again to retry");
      expect(alert.textContent).not.toContain("remains available in Reports");
      expect(screen.getByText("Deterministic evidence only")).toBeTruthy();
    });

    it("points at Reports instead of resubmission once a snapshot is saved", async () => {
      mockSubmissionKind.current = "portfolio";
      mockPortfolioPreview.mockResolvedValue(deterministicResult);
      mockSaveReviewSnapshot.mockResolvedValue(savedArtifact);
      mockListReportThreads.mockResolvedValue([reportThread]);
      mockPrepareReportEvidence.mockResolvedValue({ readiness: "ready" });
      // A post-save failure that does not depend on the separately owned
      // evidence-preparation stage, so this test stands alone.
      mockGenerateAgentTeamReport.mockRejectedValue(new Error("provider details"));

      render(<TradeReviewPage />);
      fireEvent.click(screen.getByRole("button", { name: "Generate analysis" }));

      const alert = await screen.findByRole("alert");
      expect(alert.textContent).toContain("remains available in Reports");
      expect(alert.textContent).not.toContain("submit again");
      expect(screen.getByText("Deterministic evidence only")).toBeTruthy();
    });
  });

  it("names a limited specialist state when the backend sends no notice", async () => {
    mockSubmissionKind.current = "portfolio";
    mockPortfolioPreview.mockResolvedValue(deterministicResult);
    mockSaveReviewSnapshot.mockResolvedValue(pendingSavedArtifact);
    mockListReportThreads.mockResolvedValue([reportThread]);
    mockPrepareReportEvidence.mockResolvedValue({ readiness: "ready" });
    mockGenerateAgentTeamReport.mockResolvedValue({
      ...pendingSavedArtifact,
      specialist_analysis_state: "limited",
      specialist_analysis_notice: null,
      deterministic_evidence_label: null,
    });
    mockGetReportThread.mockResolvedValue(detailForProjection("limited", null, null));

    render(<TradeReviewPage />);
    fireEvent.click(screen.getByRole("button", { name: "Generate analysis" }));

    expect(
      await screen.findByText(
        "The Agent Team analysis did not produce a full report for this review.",
      ),
    ).toBeTruthy();
    expect(screen.getByText("Deterministic evidence only")).toBeTruthy();
  });

  // P36-A1-REASON: the backend sends closed reason codes on a 409; the client
  // used to map every one of them to a single generic sentence.
  describe("surfaces the backend decline reason", () => {
    function refusal(
      reasonCodes: string[],
      limitationNotice: string | null = null,
    ): ApiRequestError {
      return new ApiRequestError(409, "HTTP 409", {
        detail: {
          code: "agent_team_generation_not_ready",
          readiness: "not_ready",
          reason_codes: reasonCodes,
          limitation_notice: limitationNotice,
        },
      });
    }

    async function renderWithRefusal(error: unknown) {
      mockSubmissionKind.current = "portfolio";
      mockPortfolioPreview.mockResolvedValue(deterministicResult);
      mockSaveReviewSnapshot.mockResolvedValue(savedArtifact);
      mockListReportThreads.mockResolvedValue([reportThread]);
      mockPrepareReportEvidence.mockResolvedValue({ readiness: "ready" });
      mockGenerateAgentTeamReport.mockRejectedValue(error);

      render(<TradeReviewPage />);
      fireEvent.click(screen.getByRole("button", { name: "Generate analysis" }));
      return screen.findByRole("alert");
    }

    const FUND_SENTENCE =
      "This is a fund or ETF. Reviews of funds are not available yet, because fund holdings and fund profile evidence are not connected to this product. Nothing was reviewed for this symbol. This is a limit of the evidence connected to this product, not an assessment of the trade.";
    const GENERIC =
      "The deterministic review is ready, but the Agent Team analysis did not complete for this review.";

    it("names the fund evidence limit instead of reporting a malfunction", async () => {
      const alert = await renderWithRefusal(refusal(["etf_evidence_contract_not_available"]));
      expect(alert.textContent).toContain(FUND_SENTENCE);
      expect(alert.textContent).not.toContain(GENERIC);
    });

    it("prefers backend-owned wording over the local copy", async () => {
      const alert = await renderWithRefusal(
        refusal(["etf_evidence_contract_not_available"], FUND_SENTENCE),
      );
      expect(alert.textContent).toContain(FUND_SENTENCE);
    });

    it("answers on the first reported code when several are reported", async () => {
      const alert = await renderWithRefusal(
        refusal(["instrument_kind_unresolved", "etf_evidence_contract_not_available"]),
      );
      expect(alert.textContent).toContain("not matched in the reviewed symbol directory");
      expect(alert.textContent).not.toContain(FUND_SENTENCE);
    });

    it("falls back to the generic sentence when no reported code is recognised", async () => {
      const alert = await renderWithRefusal(refusal(["not_a_real_reason_code"]));
      expect(alert.textContent).toContain(GENERIC);
      expect(alert.textContent).not.toContain("not_a_real_reason_code");
    });

    it.each([
      "public_evidence_not_prepared",
      "instrument_kind_not_confirmed",
      "instrument_kind_unresolved",
      "required_evidence_unavailable",
      "etf_evidence_contract_not_available",
      "evidence_privacy_validation_failed",
      "frozen_evidence_replacement_forbidden",
    ])("names the evidence limit rather than a malfunction for %s", async (code) => {
      const alert = await renderWithRefusal(refusal([code]));
      expect(alert.textContent).not.toContain(GENERIC);
      // A raw code must never reach the reader.
      expect(alert.textContent).not.toContain(code);
      // Never our data's fault stated as the trade's. See the four wording rules.
      for (const banned of ["cannot", "unsupported", "insufficient", "failed", "incomplete"]) {
        expect(alert.textContent?.toLowerCase()).not.toContain(banned);
      }
    });

    it.each([
      "public_evidence_not_prepared",
      "evidence_privacy_validation_failed",
      "frozen_evidence_replacement_forbidden",
    ])("gives our-side fault %s one shared sentence that reveals no mechanism", async (code) => {
      const alert = await renderWithRefusal(refusal([code]));
      expect(alert.textContent).toContain(
        "This review could not be prepared for analysis. Nothing about the trade was assessed, and nothing about it went wrong. You can try again.",
      );
      for (const mechanism of ["privacy", "validator", "replacement", "frozen"]) {
        expect(alert.textContent?.toLowerCase()).not.toContain(mechanism);
      }
    });

    it("falls back when the 409 body is absent or the wrong shape", async () => {
      const alert = await renderWithRefusal(new ApiRequestError(409, "HTTP 409"));
      expect(alert.textContent).toContain(GENERIC);
    });

    it("falls back when the body carries an unrecognised code discriminator", async () => {
      const alert = await renderWithRefusal(
        new ApiRequestError(409, "HTTP 409", {
          detail: { code: "something_else", reason_codes: ["etf_evidence_contract_not_available"] },
        }),
      );
      expect(alert.textContent).toContain(GENERIC);
    });
  });

  it("animates the in-progress glyph and shows an advancing elapsed reading", async () => {
    vi.useFakeTimers();
    try {
      mockSubmissionKind.current = "portfolio";
      mockPortfolioPreview.mockResolvedValue(deterministicResult);
      mockSaveReviewSnapshot.mockResolvedValue(savedArtifact);
      mockListReportThreads.mockResolvedValue([reportThread]);
      mockPrepareReportEvidence.mockResolvedValue({ readiness: "ready" });
      mockGenerateAgentTeamReport.mockImplementation(
        () => new Promise<SavedReviewArtifactRead>(() => {}),
      );

      const { container } = render(<TradeReviewPage />);
      fireEvent.click(screen.getByRole("button", { name: "Generate analysis" }));
      await vi.advanceTimersByTimeAsync(0);

      const progress = screen.getByRole("status", { name: "Analysis progress" });
      expect(progress.querySelector(".mp-spin")).toBeTruthy();
      expect(progress.textContent).toContain("Elapsed 0:00");

      await vi.advanceTimersByTimeAsync(65_000);
      expect(progress.textContent).toContain("Elapsed 1:05");
      // The reading must not be announced on every tick.
      expect(container.querySelector('[aria-hidden="true"]')).toBeTruthy();
    } finally {
      vi.useRealTimers();
    }
  });

  it("gives failure its own weight rather than the informational accent", async () => {
    mockPreview.mockRejectedValue(new Error("upstream details"));

    render(<TradeReviewPage />);
    fireEvent.click(screen.getByRole("button", { name: "Generate analysis" }));

    await screen.findByRole("alert");
    const progress = screen.getByRole("status", { name: "Analysis progress" });
    expect(progress.getAttribute("style")).toContain("var(--mp-block)");
    // Not colour alone: the glyph swaps and the spin stops.
    expect(progress.querySelector(".mp-spin")).toBeNull();
    expect(progress.textContent).toContain("deterministic review did not complete.");
  });

  it("does not request Agent Team generation when public evidence preparation fails", async () => {
    mockSubmissionKind.current = "portfolio";
    mockPortfolioPreview.mockResolvedValue(deterministicResult);
    mockSaveReviewSnapshot.mockResolvedValue(savedArtifact);
    mockListReportThreads.mockResolvedValue([reportThread]);
    mockPrepareReportEvidence.mockRejectedValue(new Error("source details"));

    render(<TradeReviewPage />);
    fireEvent.click(screen.getByRole("button", { name: "Generate analysis" }));

    expect(
      await screen.findByText(
        "The evidence snapshot was saved, but its public evidence could not be prepared for Agent Team analysis.",
      ),
    ).toBeTruthy();
    expect(mockPrepareReportEvidence).toHaveBeenCalledWith("user-1", "thread-1");
    expect(mockGenerateAgentTeamReport).not.toHaveBeenCalled();
    expect(mockGetReportThread).not.toHaveBeenCalled();
    expect(screen.getByText("Deterministic review rendered")).toBeTruthy();
  });
});
