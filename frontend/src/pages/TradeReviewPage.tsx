import { useEffect, useState } from "react";
import {
  generateAgentTeamReport,
  getReportThread,
  listReportThreads,
  prepareReportEvidence,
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
  AgentTeamGenerationNotReadyDetailRead,
  AgentTeamGenerationNotReadyReasonCode,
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
type FailureStage =
  | "deterministic review"
  | "snapshot save"
  | "evidence preparation"
  | "Agent Team analysis"
  | "report loading";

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

// The single legal value of the backend's DeterministicEvidenceLabel union, held
// locally so the label can FAIL CLOSED. Several chain failures leave the results
// panel rendered with no backend projection to carry the label; without a local
// fallback those screens show deterministic figures with nothing saying so. The
// union has exactly one member, so this cannot drift from backend vocabulary.
const DETERMINISTIC_ONLY_LABEL: DeterministicEvidenceLabel = "Deterministic evidence only";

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
  const [startedAt, setStartedAt] = useState<number | null>(null);
  const [elapsedMs, setElapsedMs] = useState(0);

  async function handleSubmit(submission: TradeReviewSubmission) {
    setStartedAt(Date.now());
    setElapsedMs(0);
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
        deterministicEvidenceLabel: DETERMINISTIC_ONLY_LABEL,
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
    try {
      await prepareReportEvidence(userId, thread.id);
    } catch (err) {
      setFailure({
        stage: "evidence preparation",
        message: safeChainError("evidence preparation", err),
      });
      setStage("failed");
      return;
    }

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

  useEffect(() => {
    if (!busy || startedAt === null) return;
    const id = window.setInterval(() => setElapsedMs(Date.now() - startedAt), 1000);
    return () => window.clearInterval(id);
  }, [busy, startedAt]);

  const elapsedLabel = busy ? formatElapsed(elapsedMs) : null;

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
              elapsedLabel={elapsedLabel}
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
                elapsedLabel={elapsedLabel}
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
              elapsedLabel={null}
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

/** mm:ss for the in-progress elapsed reading. Display only. */
function formatElapsed(ms: number): string {
  const total = Math.max(0, Math.floor(ms / 1000));
  const minutes = Math.floor(total / 60);
  const seconds = total % 60;
  return `${minutes}:${String(seconds).padStart(2, "0")}`;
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

/**
 * Reader sentences for the backend's closed refusal vocabulary.
 *
 * A refusal on this path is about the EVIDENCE behind a symbol, not about the
 * trade. Left unmapped, a code reports as "analysis did not complete", which
 * reads as a malfunction. Add a code here and it is surfaced — the table is the
 * extension point, not a special case.
 *
 * Complete: every reason code answers. Four rules govern this wording — name the
 * evidence lane and never the trade, state what WAS reviewed and not only what
 * was not, say the neutrality disclaimer explicitly, and never use cannot /
 * unsupported / insufficient / failed / incomplete about the trade. Each is true
 * of our data and would be read as true of the idea. A raw code is never
 * rendered.
 *
 * The last three share one string DELIBERATELY, and it must stay identical. They
 * are our own faults, not scope boundaries: distinguishing them would tell a
 * reader that a privacy validator rejected their artifact, or that a source
 * replacement was attempted against their frozen evidence. Neither is actionable,
 * both are alarming, and the second is internal mechanism a reader should never
 * see. The reason codes are already on the wire; rendering one sentence for all
 * three keeps the reader boundary that api/routes/reports.py:138 keeps on the
 * saved-artifact path.
 */
const OUR_SIDE_SENTENCE =
  "This review could not be prepared for analysis. Nothing about the trade was assessed, and nothing about it went wrong. You can try again.";

const AGENT_TEAM_DECLINE_SENTENCES: Record<AgentTeamGenerationNotReadyReasonCode, string> = {
  etf_evidence_contract_not_available:
    "This is a fund or ETF. Reviews of funds are not available yet, because fund holdings and fund profile evidence are not connected to this product. Nothing was reviewed for this symbol. This is a limit of the evidence connected to this product, not an assessment of the trade.",
  instrument_kind_unresolved:
    "This symbol was not matched in the reviewed symbol directory, so no evidence was gathered for it. Nothing was reviewed. Check the symbol, or try again later. This is a limit of the directory connected to this product, not an assessment of the trade.",
  instrument_kind_not_confirmed:
    "The instrument type for this symbol came from your entry and was not confirmed against the reviewed symbol directory. Because the evidence gathered depends on the instrument type, the review was not run. This is a limit of what the product has confirmed, not an assessment of the trade.",
  required_evidence_unavailable:
    "Some of the evidence this review requires was not available for this symbol. Portfolio impact and concentration were still reviewed from your saved snapshot; the public evidence was not. This describes the evidence available to this review, not the merits of the trade.",
  public_evidence_not_prepared: OUR_SIDE_SENTENCE,
  evidence_privacy_validation_failed: OUR_SIDE_SENTENCE,
  frozen_evidence_replacement_forbidden: OUR_SIDE_SENTENCE,
};

/** Narrow an error body to the refusal contract. Shape-checked, never trusted. */
function agentTeamRefusalDetail(body: unknown): AgentTeamGenerationNotReadyDetailRead | null {
  if (typeof body !== "object" || body === null) return null;
  const detail = (body as { detail?: unknown }).detail;
  if (typeof detail !== "object" || detail === null) return null;
  const candidate = detail as Partial<AgentTeamGenerationNotReadyDetailRead>;
  if (candidate.code !== "agent_team_generation_not_ready") return null;
  if (!Array.isArray(candidate.reason_codes)) return null;
  return candidate as AgentTeamGenerationNotReadyDetailRead;
}

/**
 * The sentence for a refusal. Backend-owned wording wins when it is on the wire;
 * otherwise the first mapped reason code answers. Null when nothing is mapped,
 * so the caller keeps its generic sentence.
 */
function agentTeamDeclineSentence(body: unknown): string | null {
  const detail = agentTeamRefusalDetail(body);
  if (!detail) return null;
  if (detail.limitation_notice) return detail.limitation_notice;
  for (const code of detail.reason_codes) {
    // reason_codes crosses the wire shape-checked but not value-checked, so an
    // unrecognised string must miss the table rather than index into it blindly.
    const sentence: string | undefined = AGENT_TEAM_DECLINE_SENTENCES[code];
    if (sentence) return sentence;
  }
  return null;
}

function safeChainError(stage: FailureStage, error: unknown): string {
  if (error instanceof ApiRequestError) {
    if (stage === "Agent Team analysis" && error.status === 409) {
      return (
        agentTeamDeclineSentence(error.body) ??
        "The deterministic review is ready, but the Agent Team analysis did not complete for this review."
      );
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
  if (stage === "evidence preparation") {
    return "The evidence snapshot was saved, but its public evidence could not be prepared for Agent Team analysis.";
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
  elapsedLabel,
}: {
  stage: ChainStage;
  failure: ChainFailure | null;
  hasReport: boolean;
  hasDeterministicEvidence: boolean;
  snapshotSaved: boolean;
  specialistProjection: SpecialistProjection;
  /** mm:ss while a chain request is in flight, else null. */
  elapsedLabel: string | null;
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
  // FAIL CLOSED. Several chain failures return before any backend projection is
  // stored, yet the deterministic results panel is already rendered. Gating the
  // label on a backend string left those screens showing figures with nothing
  // saying they are deterministic-only — a false impression by absence.
  const deterministicEvidenceLabel = deterministicOnly
    ? specialistProjection.deterministicEvidenceLabel ?? DETERMINISTIC_ONLY_LABEL
    : null;
  // The head states what happened; the alert below carries the specific detail
  // and the next step, so the two no longer restate each other. The old copy
  // said the review "remains available when it has already finished" — a
  // condition the reader cannot evaluate about their own screen.
  const message = failure
    ? `${failure.stage} did not complete.`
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
                  // A null backend notice used to render an empty card here.
                  ? specialistProjection.notice
                    ? ""
                    : "The Agent Team analysis did not produce a full report for this review."
                : stage === "complete"
                  ? specialistComplete
                    ? "Report ready. The deterministic review remains available above."
                    : "The deterministic review is ready."
                  : "";

  // Failure needs a next step the reader can act on. The duplicate-snapshot risk
  // exists only once a snapshot is saved, so resubmission is offered on every
  // path that saved nothing — including the three pre-projection failures.
  const failureNextStep = !failure
    ? null
    : snapshotSaved
      ? "The deterministic review below is unaffected. Its evidence snapshot was saved and remains available in Reports."
      : hasDeterministicEvidence
        ? "The deterministic review below is unaffected. Nothing was saved or generated — adjust the inputs and submit again to retry."
        : "Nothing was saved or generated. Adjust the inputs and submit again.";

  return (
    <section
      style={{ ...styles.progress, ...(failure ? styles.progressFailed : undefined) }}
      role="status"
      aria-live="polite"
      aria-label="Analysis progress"
    >
      <div style={styles.progressHead}>
        {/* Failure carries its own weight: alert glyph + block tone + the rule
            on the left edge. Never colour alone. */}
        <span
          style={{ ...styles.progressIcon, ...(failure ? styles.progressIconFailed : undefined) }}
          aria-hidden="true"
        >
          <MpIcon
            name={failure ? "alert" : "refresh"}
            size={15}
            className={elapsedLabel ? "mp-spin" : undefined}
          />
        </span>
        <div>
          <p style={styles.progressTitle}>Analysis progress</p>
          <p style={styles.progressMessage}>{message}</p>
          {/* aria-hidden: this section is aria-live, and a per-second reading
              would otherwise be announced on every tick. */}
          {elapsedLabel && (
            <p style={styles.progressElapsed} aria-hidden="true">Elapsed {elapsedLabel}</p>
          )}
          {deterministicEvidenceLabel && (
            <p style={styles.deterministicOnly} role="note">
              {deterministicEvidenceLabel}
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
      {failure && (
        <div role="alert">
          <p style={styles.progressFailure}>{failure.message}</p>
          {failureNextStep && <p style={styles.progressFailure}>{failureNextStep}</p>}
        </div>
      )}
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
  progressFailed: { borderLeftColor: "var(--mp-block)" },
  progressHead: { display: "flex", gap: "var(--space-3)", alignItems: "flex-start" },
  progressIcon: { color: "var(--mp-accent)", flexShrink: 0, marginTop: 2 },
  progressIconFailed: { color: "var(--mp-block)" },
  // --mp-mute, not --mp-mute-2: the reading is aria-hidden (see the render), so
  // low contrast would remove it for low-vision and screen-reader users at once,
  // and answering "is this stalled?" is its only job.
  progressElapsed: { margin: "var(--space-1) 0 0", color: "var(--mp-mute)", fontSize: "var(--font-size-xs)", fontFamily: "var(--mp-font-mono)", fontVariantNumeric: "tabular-nums" },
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
  progressFailure: { margin: "var(--space-2) 0 0", color: "var(--mp-ink-2)", fontSize: "var(--font-size-xs)", lineHeight: 1.5 },
};
