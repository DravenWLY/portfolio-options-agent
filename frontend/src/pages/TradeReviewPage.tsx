import { useState } from "react";
import {
  generateAgentTeamReport,
  getReportThread,
  listReportThreads,
  saveReviewSnapshotFromTradeReview,
} from "../api/reports";
import { tradeReviewsApi } from "../api/tradeReviews";
import { ApiRequestError } from "../api/client";
import TradeReviewForm from "../components/trade-review/TradeReviewForm";
import TradeReviewResults from "../components/trade-review/TradeReviewResults";
import { LoadingSkeleton, EmptyState } from "../components/shared/StateViews";
import { Badge, PageHeader, SafetyStrip, MpIcon } from "../components/shared/mp";
import ReportDetail from "../components/reports/ReportDetail";
import SkyframeSurface from "../components/shared/SkyframeSurface";
import { useAccountContext } from "../context/useAccountContext";
import type {
  DeterministicEvidenceLabel,
  ReportThreadDetailRead,
  ReportThreadRead,
  SavedReviewArtifactRead,
  SpecialistAnalysisNotice,
  SpecialistAnalysisState,
} from "../types/api";
import type { TradeReviewSubmission, TradeReviewWorkspaceRead } from "../types/tradeReview";

type ChainStage =
  | "idle"
  | "reviewing"
  | "saving"
  | "generating"
  | "deterministic_preview"
  | "specialist_pending"
  | "specialist_limited"
  | "specialist_unavailable"
  | "complete"
  | "failed";
type FailureStage = "deterministic review" | "snapshot save" | "Agent Team analysis" | "report loading";

interface ChainFailure {
  stage: FailureStage;
  message: string;
}

interface SpecialistProjection {
  state: SpecialistAnalysisState | null;
  notice: SpecialistAnalysisNotice | null;
  deterministicEvidenceLabel: DeterministicEvidenceLabel | null;
}

const emptySpecialistProjection: SpecialistProjection = {
  state: null,
  notice: null,
  deterministicEvidenceLabel: null,
};

// Synthetic preview is a local inspection path, not a saved reader projection.
// It has no backend specialist carrier, so preserve the separately reviewed
// synthetic-only label without using it for saved/report stages.
const SYNTHETIC_PREVIEW_LABEL: DeterministicEvidenceLabel = "Deterministic evidence only";

function projectionFrom(
  read: Pick<ReportThreadRead, "specialist_analysis_state" | "specialist_analysis_notice" | "deterministic_evidence_label">,
): SpecialistProjection {
  return {
    state: read.specialist_analysis_state,
    notice: read.specialist_analysis_notice,
    deterministicEvidenceLabel: read.deterministic_evidence_label,
  };
}

function stageForSpecialistState(state: SpecialistAnalysisState | null): ChainStage {
  if (state === "pending") return "specialist_pending";
  if (state === "limited") return "specialist_limited";
  return "specialist_unavailable";
}

/**
 * Trade Review's single-click chain. The deterministic result is stored as
 * soon as it arrives and is never discarded if a later persistence or
 * generation step fails.
 */
export default function TradeReviewPage() {
  const { selectedUser } = useAccountContext();
  const [stage, setStage] = useState<ChainStage>("idle");
  const [data, setData] = useState<TradeReviewWorkspaceRead | null>(null);
  const [reportThread, setReportThread] = useState<ReportThreadRead | null>(null);
  const [reportDetail, setReportDetail] = useState<ReportThreadDetailRead | null>(null);
  const [failure, setFailure] = useState<ChainFailure | null>(null);
  const [specialistProjection, setSpecialistProjection] = useState<SpecialistProjection>(emptySpecialistProjection);

  async function handleSubmit(submission: TradeReviewSubmission) {
    setStage("reviewing");
    setData(null);
    setReportThread(null);
    setReportDetail(null);
    setFailure(null);
    setSpecialistProjection(emptySpecialistProjection);

    let deterministic: TradeReviewWorkspaceRead | null = null;
    try {
      deterministic =
        submission.kind === "portfolio"
          ? await tradeReviewsApi.portfolioPreview(submission.payload, selectedUser?.id ?? null)
          : await tradeReviewsApi.preview(submission.payload);
    } catch (err) {
      setFailure({ stage: "deterministic review", message: safeChainError("deterministic review", err) });
      setStage("failed");
      return;
    }

    if (!deterministic) {
      setFailure({
        stage: "deterministic review",
        message: "The deterministic review returned no content. Nothing was saved or generated.",
      });
      setStage("failed");
      return;
    }

    setData(deterministic);

    // Synthetic mode intentionally remains a local preview. It has no saved
    // evidence source or user-owned report thread to hand to the next stages.
    if (submission.kind === "synthetic") {
      setSpecialistProjection({
        ...emptySpecialistProjection,
        deterministicEvidenceLabel: SYNTHETIC_PREVIEW_LABEL,
      });
      setStage("deterministic_preview");
      return;
    }

    const userId = selectedUser?.id;
    const sourceReference = deterministic.saved_review_source_reference;
    if (!userId || !sourceReference) {
      setFailure({
        stage: "snapshot save",
        message: "The deterministic review is ready, but it could not be saved for Agent Team analysis.",
      });
      setStage("failed");
      return;
    }

    setStage("saving");
    let saved: SavedReviewArtifactRead;
    try {
      saved = await saveReviewSnapshotFromTradeReview(userId, {
        source_kind: "trade_review_workspace",
        source_reference: sourceReference,
        title: buildSnapshotTitle(deterministic),
        report_type: "saved_review_artifact",
      });
    } catch (err) {
      setFailure({ stage: "snapshot save", message: safeChainError("snapshot save", err) });
      setStage("failed");
      return;
    }

    if (saved.status !== "saved") {
      setFailure({
        stage: "snapshot save",
        message: "The deterministic review is ready, but its evidence snapshot was not saved.",
      });
      setStage("failed");
      return;
    }
    setSpecialistProjection(projectionFrom(saved));

    let thread: ReportThreadRead | null;
    try {
      const threads = await listReportThreads(userId);
      thread = findCreatedThread(threads, saved);
    } catch {
      setFailure({
        stage: "snapshot save",
        message: "The evidence snapshot was saved, but its report could not be located to continue analysis.",
      });
      setStage("failed");
      return;
    }

    if (!thread) {
      setFailure({
        stage: "snapshot save",
        message: "The evidence snapshot was saved, but its report could not be located to continue analysis.",
      });
      setStage("failed");
      return;
    }

    setReportThread(thread);
    setStage("generating");
    try {
      const generated = await generateAgentTeamReport(userId, thread.id);
      setSpecialistProjection(projectionFrom(generated));
    } catch (err) {
      setFailure({ stage: "Agent Team analysis", message: safeChainError("Agent Team analysis", err) });
      setStage("failed");
      return;
    }

    try {
      const detail = await getReportThread(userId, thread.id);
      const projection = projectionFrom(detail);
      setSpecialistProjection(projection);
      if (projection.state === "available") {
        setReportDetail(detail);
        setStage("complete");
      } else {
        setStage(stageForSpecialistState(projection.state));
      }
    } catch (err) {
      setFailure({ stage: "report loading", message: safeChainError("report loading", err) });
      setStage("failed");
    }
  }

  const busy = stage === "reviewing" || stage === "saving" || stage === "generating";

  return (
    <SkyframeSurface className="mp-surface" maxWidth={1280}>
      <PageHeader
        eyebrow="Workspace · trade review"
        title="Review trade"
        sub="Inputs validate for shape only. The backend owns every financial calculation. Outputs separate deterministic facts, agent commentary, and any narrative report. Manual review only — no order is placed, no broker action is taken."
        right={
          <>
            <Badge tone="info" dot>read-only</Badge>
            <Badge tone="mute" dot={false}>analysis-only</Badge>
          </>
        }
      />

      <div className="mp-trade-review-grid" style={styles.grid}>
        <aside className="mp-trade-review-form-rail" style={styles.formRail}>
          <TradeReviewForm onSubmit={handleSubmit} busy={busy} />
        </aside>

        <section style={styles.resultsCol} aria-label="Trade review results">
          {stage === "idle" && (
            <EmptyState
              title="No analysis generated yet"
              body="Fill in the trade intent and portfolio context, then click Generate analysis."
            />
          )}
          {busy && !data && (
            <ChainProgress
              stage={stage}
              failure={null}
              hasReport={false}
              hasDeterministicEvidence={false}
              snapshotSaved={false}
              specialistProjection={emptySpecialistProjection}
            />
          )}
          {data && (
            <>
              <ChainProgress
                stage={stage}
                failure={failure}
                hasReport={Boolean(reportDetail)}
                hasDeterministicEvidence
                snapshotSaved={Boolean(reportThread)}
                specialistProjection={specialistProjection}
              />
              <TradeReviewResults data={data} />
            </>
          )}
          {stage === "failed" && !data && (
            <ChainProgress
              stage={stage}
              failure={failure}
              hasReport={false}
              hasDeterministicEvidence={false}
              snapshotSaved={false}
              specialistProjection={emptySpecialistProjection}
            />
          )}
          {stage === "complete" && !data && <LoadingSkeleton rows={4} label="Preparing report…" />}
          {stage === "complete" && reportDetail && reportThread && (
            <ReportDetail
              selectedThread={reportThread}
              detail={reportDetail}
              status="success"
              error={null}
              onRetry={() => undefined}
              isGenerating={false}
              generateError={null}
              onGenerate={() => undefined}
              showGenerateControl={false}
            />
          )}
        </section>
      </div>

      <SafetyStrip
        items={[
          "Analysis only",
          "Manual trade review",
          "Not an order recommendation",
          "Data freshness may affect review quality",
        ]}
      />
    </SkyframeSurface>
  );
}

function buildSnapshotTitle(data: TradeReviewWorkspaceRead): string {
  const intent = data.trade_intent_summary;
  const symbol = intent.symbol ?? intent.underlying_symbol ?? null;
  const flow = data.supported_flow.replace(/_/g, " ");
  const base = symbol ? `Trade review · ${flow} · ${symbol}` : `Trade review · ${flow}`;
  return base.slice(0, 200);
}

function findCreatedThread(threads: ReportThreadRead[], saved: SavedReviewArtifactRead): ReportThreadRead | null {
  const matches = threads.filter(
    (thread) =>
      thread.title === saved.report.title &&
      thread.report_type === saved.report.report_type &&
      thread.created_at === saved.report.created_at,
  );
  return matches.length === 1 ? matches[0] : null;
}

function safeChainError(stage: FailureStage, error: unknown): string {
  if (error instanceof ApiRequestError) {
    if (stage === "Agent Team analysis" && error.status === 409) {
      return "The deterministic review is ready, but the Agent Team analysis did not complete for this review.";
    }
    if (error.status >= 500) {
      if (stage === "deterministic review") {
        return "The deterministic review is temporarily unavailable. Nothing was saved or generated.";
      }
      return `The ${stage.toLowerCase()} is temporarily unavailable. The deterministic review remains available.`;
    }
  }
  if (stage === "snapshot save") {
    return "The deterministic review is ready, but the evidence snapshot could not be saved for analysis.";
  }
  if (stage === "report loading") {
    return "The Agent Team analysis completed, but the saved report could not be opened yet.";
  }
  if (stage === "Agent Team analysis") {
    return "The deterministic review is ready, but the Agent Team analysis did not complete.";
  }
  return "The deterministic review could not be completed. Nothing was saved or generated.";
}

function ChainProgress({
  stage,
  failure,
  hasReport,
  hasDeterministicEvidence,
  snapshotSaved,
  specialistProjection,
}: {
  stage: ChainStage;
  failure: ChainFailure | null;
  hasReport: boolean;
  hasDeterministicEvidence: boolean;
  snapshotSaved: boolean;
  specialistProjection: SpecialistProjection;
}) {
  const steps = [
    { id: "reviewing", label: "Deterministic review" },
    { id: "saving", label: "Save evidence snapshot" },
    { id: "generating", label: "Agent Team analysis" },
    { id: "complete", label: "Report ready" },
  ] as const;
  const specialistComplete = specialistProjection.state === "available" && hasReport;
  const specialistPending = stage === "generating" || stage === "specialist_pending";
  const deterministicOnly = hasDeterministicEvidence && !specialistComplete;
  const showSpecialistNotice =
    failure !== null || stage === "specialist_limited" || stage === "specialist_unavailable";
  const message = failure
    ? `${failure.stage} did not complete. The deterministic review remains available when it has already finished.`
    : stage === "reviewing"
      ? "Preparing the deterministic review…"
      : stage === "saving"
        ? "Saving the deterministic evidence so the analysis can continue…"
        : stage === "generating"
          ? "The Agent Team is analyzing the saved evidence. This can take a few minutes…"
          : stage === "deterministic_preview"
            ? "Synthetic preview complete. No snapshot or report was created."
              : stage === "specialist_pending"
                ? "The Agent Team analysis is still in progress."
                : stage === "specialist_limited" || stage === "specialist_unavailable"
                  ? ""
                : stage === "complete"
                  ? specialistComplete
                    ? "Report ready. The deterministic review remains available above."
                    : "The deterministic review is ready."
                  : "";

  return (
    <section style={styles.progress} role="status" aria-live="polite" aria-label="Analysis progress">
      <div style={styles.progressHead}>
        <span style={styles.progressIcon} aria-hidden="true"><MpIcon name={failure ? "alert" : "refresh"} size={15} /></span>
        <div>
          <p style={styles.progressTitle}>Analysis progress</p>
          <p style={styles.progressMessage}>{message}</p>
          {deterministicOnly && specialistProjection.deterministicEvidenceLabel && (
            <p style={styles.deterministicOnly} role="note">
              {specialistProjection.deterministicEvidenceLabel}
            </p>
          )}
          {showSpecialistNotice && specialistProjection.notice && (
            <p style={styles.specialistNotice} role="note">
              {specialistProjection.notice}
            </p>
          )}
        </div>
      </div>
      <ol style={styles.steps} aria-label="Analysis stages">
        {steps.map((step, index) => {
          const completed =
            stage === "deterministic_preview"
              ? index === 0
              : index === 0
                ? hasDeterministicEvidence
                : index === 1
                  ? snapshotSaved
                  : index === 2
                    ? specialistComplete
                    : hasReport && specialistComplete;
          const current =
            (index === 0 && stage === "reviewing") ||
            (index === 1 && stage === "saving") ||
            (index === 2 && specialistPending);
          const state = completed ? "complete" : current ? "current" : "pending";
          return (
            <li
              key={step.id}
              style={{
                ...styles.step,
                ...(state === "complete" ? styles.stepComplete : {}),
                ...(state === "current" ? styles.stepCurrent : {}),
              }}
              data-state={state}
            >
              <span
                style={{
                  ...styles.stepMark,
                  ...(state === "complete" ? styles.stepMarkComplete : {}),
                  ...(state === "current" ? styles.stepMarkCurrent : {}),
                }}
                aria-hidden="true"
              >{completed ? "✓" : index + 1}</span>
              <span>{step.label}</span>
            </li>
          );
        })}
      </ol>
      {failure && <p style={styles.progressFailure} role="alert">{failure.message}</p>}
    </section>
  );
}

const styles: Record<string, React.CSSProperties> = {
  grid: { display: "grid", gap: "var(--space-6)", minWidth: 0 },
  formRail: { alignSelf: "flex-start", paddingRight: 2, minWidth: 0 },
  resultsCol: { display: "flex", flexDirection: "column", gap: "var(--space-4)", minWidth: 0 },
  progress: {
    border: "1px solid var(--mp-rule)",
    borderLeft: "3px solid var(--mp-accent)",
    borderRadius: "var(--radius-md)",
    background: "var(--mp-card)",
    padding: "var(--space-4)",
  },
  progressHead: { display: "flex", gap: "var(--space-3)", alignItems: "flex-start" },
  progressIcon: { color: "var(--mp-accent)", flexShrink: 0, marginTop: 2 },
  progressTitle: { margin: 0, color: "var(--mp-ink)", fontWeight: 700, fontSize: "var(--font-size-sm)" },
  progressMessage: { margin: "var(--space-1) 0 0", color: "var(--mp-mute)", fontSize: "var(--font-size-xs)", lineHeight: 1.5 },
  deterministicOnly: { margin: "var(--space-2) 0 0", color: "var(--mp-ink-2)", fontSize: "var(--font-size-xs)", fontWeight: 700, letterSpacing: "0.04em", textTransform: "uppercase" },
  specialistNotice: { margin: "var(--space-2) 0 0", color: "var(--mp-ink-2)", fontSize: "var(--font-size-xs)", lineHeight: 1.5 },
  steps: { display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(140px, 1fr))", gap: "var(--space-2)", listStyle: "none", padding: 0, margin: "var(--space-4) 0 0" },
  step: { display: "flex", alignItems: "center", gap: "var(--space-1)", color: "var(--mp-mute)", fontSize: "var(--font-size-xs)", minWidth: 0, overflowWrap: "anywhere" },
  stepComplete: { color: "var(--mp-live)" },
  stepCurrent: { color: "var(--mp-ink-2)", fontWeight: 700 },
  stepMark: { display: "inline-flex", alignItems: "center", justifyContent: "center", width: 20, height: 20, borderRadius: "50%", borderWidth: 1, borderStyle: "solid", borderColor: "var(--mp-rule)", flexShrink: 0, fontSize: 11, fontFamily: "var(--mp-font-mono)" },
  stepMarkComplete: { borderColor: "var(--mp-live)", backgroundColor: "var(--mp-live-soft)" },
  stepMarkCurrent: { borderColor: "var(--mp-accent)", backgroundColor: "var(--mp-accent-soft)" },
  progressFailure: { margin: "var(--space-3) 0 0", color: "var(--mp-ink-2)", fontSize: "var(--font-size-xs)", lineHeight: 1.5 },
};
