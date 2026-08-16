/**
 * ReportDetail — the report "reading view" (right pane of the Reports
 * workspace), in the "analyst memo" direction.
 *
 * Hierarchy: a compact provenance trust strip, then the projected analyst
 * sections grouped into a PRIMARY
 * portfolio-aware band (full editorial memo blocks) and a SECONDARY public
 * "market context" band (compact cards), with saved scope and sources as
 * supporting provenance below. When no analysis exists yet, the saved snapshot
 * is shown honestly as a complete kept analysis with an optional action to
 * generate one.
 *
 * P36-T7: analyst content comes ONLY from the frozen
 * `agent_team_report.role_sections` projection. There is no final-synthesis
 * lede, no deterministic or raw-summary fallback, and an empty section renders
 * nothing rather than a placeholder or warning.
 *
 * Timestamps stay honest and distinct (snapshot saved vs report generated) and
 * live in the trust strip; the technical read/build time is not surfaced.
 *
 * Generation is manual and explicit; while a request is in flight the body shows
 * a transient generating affordance over the saved detail (parent owns the
 * single-flight request) and the prior body stays visible — no skeleton flash.
 * Stale guard: a newly selected report shows a skeleton until its own detail
 * loads. All content is read from the saved record only.
 */
import { MpIcon } from "../shared/mp";
import { EmptyState, ErrorState, LoadingSkeleton } from "../shared/StateViews";
import type {
  AgentTeamReportRoleSectionRead,
  ReportThreadDetailRead,
  ReportThreadRead,
} from "../../types/api";
import AgentRoleSection from "./AgentRoleSection";
import CalculatedFiguresSection from "./CalculatedFiguresSection";
import GenerateAgentTeamReport from "./GenerateAgentTeamReport";
import ReportProvenance from "./ReportProvenance";
import ReportTrustStrip from "./ReportTrustStrip";
import { reportTypeLabel } from "./reportStatus";

export type ReportDetailStatus = "idle" | "loading" | "success" | "error";

interface ReportDetailProps {
  selectedThread: ReportThreadRead | null;
  detail: ReportThreadDetailRead | null;
  status: ReportDetailStatus;
  error: string | null;
  onRetry: () => void;
  isGenerating: boolean;
  generateError: string | null;
  onGenerate: () => void;
  showGenerateControl?: boolean;
}

export default function ReportDetail({
  selectedThread,
  detail,
  status,
  error,
  onRetry,
  isGenerating,
  generateError,
  onGenerate,
  showGenerateControl = true,
}: ReportDetailProps) {
  if (!selectedThread) {
    return (
      <section style={styles.pane} aria-label="Opened report">
        <EmptyState
          icon={<MpIcon name="reports" size={28} />}
          title="Select a saved report"
          body="Choose a saved analysis from the library to read its Agent Team report and the saved scope and sources behind it."
        />
      </section>
    );
  }

  const detailMatchesSelection = Boolean(detail && detail.id === selectedThread.id);
  const showBody = detailMatchesSelection && detail;

  return (
    <section style={styles.pane} aria-label="Opened report">
      <ReportHeader thread={selectedThread} />

      {!showBody && status === "error" && (
        <ErrorState message={error ?? "Failed to load the report."} onRetry={onRetry} />
      )}
      {!showBody && status !== "error" && (
        <LoadingSkeleton rows={6} label="Loading report…" />
      )}
      {showBody && detail && (
          <ReportBody
            detail={detail}
            isGenerating={isGenerating}
            generateError={generateError}
            onGenerate={onGenerate}
            showGenerateControl={showGenerateControl}
          />
      )}
    </section>
  );
}

function ReportHeader({ thread }: { thread: ReportThreadRead }) {
  return (
    <header style={styles.header}>
      <div style={styles.headerText}>
        <h2 className="mp-display" style={styles.title}>
          {thread.title}
        </h2>
        <span style={styles.headerMeta}>
          <span style={styles.type}>{reportTypeLabel(thread.report_type)}</span>
        </span>
      </div>
    </header>
  );
}

function ReportBody({
  detail,
  isGenerating,
  generateError,
  onGenerate,
  showGenerateControl,
}: {
  detail: ReportThreadDetailRead;
  isGenerating: boolean;
  generateError: string | null;
  onGenerate: () => void;
  showGenerateControl: boolean;
}) {
  const summary = detail.agent_summary;
  const hasScope = detail.scope_metadata !== null;
  const canGenerate = detail.agent_team_report === null && hasScope;
  const canRetry = detail.agent_team_retry_eligible === true;
  const projectedRoles = (detail.agent_team_report?.role_sections ?? []).filter(
    (role) => Boolean(role.section_markdown?.trim()),
  );
  const { primary, context } = splitProjectedRoles(projectedRoles);
  const hasRoles = projectedRoles.length > 0;
  const hasZeroProjectedRoles =
    !hasRoles && (detail.agent_team_report !== null || canRetry);

  return (
    <div style={styles.body}>
      <ReportTrustStrip
        createdAt={detail.created_at}
        reportGeneratedAt={summary?.report_generated_at ?? null}
        scope={detail.scope_metadata}
      />

      {hasZeroProjectedRoles && <ZeroSectionNote />}

      {showGenerateControl && (canGenerate || canRetry) && (
        <GenerateAgentTeamReport
          variant={canRetry ? "retry" : "generate"}
          generating={isGenerating}
          error={generateError}
          onGenerate={onGenerate}
        />
      )}

      {hasRoles && (
        <section style={styles.roles} aria-label="Analyst sections">
          {primary.length > 0 && (
            <>
              <BandHeader label="Portfolio-aware analysis" pill="Primary" tone="accent" />
              {primary.map((role) => (
                <AgentRoleSection key={role.role_name} role={role} variant="primary" />
              ))}
            </>
          )}

          {context.length > 0 && (
            <div style={styles.contextBand}>
              <div style={styles.contextBandHead}>
                <span style={styles.contextBandTitle}>Market context</span>
                <span style={styles.secondaryPill}>Secondary</span>
                <span style={styles.bandSpacer} />
              </div>
              <div style={styles.contextGrid}>
                {context.map((role) => (
                  <AgentRoleSection key={role.role_name} role={role} variant="context" />
                ))}
              </div>
            </div>
          )}
        </section>
      )}

      {detail.agent_team_report?.calculated_figures && (
        <CalculatedFiguresSection figures={detail.agent_team_report.calculated_figures} />
      )}

      <ReportProvenance
        scope={detail.scope_metadata}
        publicEvidenceAttribution={detail.public_evidence_attribution}
      />
    </div>
  );
}

function ZeroSectionNote() {
  return (
    <div role="note" style={styles.banner}>
      <span aria-hidden="true" style={{ ...styles.bannerIcon, color: "var(--mp-mute)" }}>
        <MpIcon name="info" size={16} />
      </span>
      <p style={styles.bannerText}>
        No analyst sections are available for this report.
        <br />
        No analysis was produced — this is not a finding about your portfolio.
        <br />
        The saved scope and sources below are unchanged.
      </p>
    </div>
  );
}

function splitProjectedRoles(roles: AgentTeamReportRoleSectionRead[]) {
  const primaryNames = ["risk_management_agent", "portfolio_manager_agent"];
  const primary = primaryNames
    .map((roleName) => roles.find((role) => role.role_name === roleName))
    .filter((role): role is AgentTeamReportRoleSectionRead => Boolean(role));
  return { primary, context: roles.filter((role) => !primaryNames.includes(role.role_name)) };
}

function BandHeader({ label, pill, tone }: { label: string; pill: string; tone: "accent" }) {
  return (
    <div style={styles.bandHead}>
      <span style={styles.bandTitle}>{label}</span>
      <span
        style={{
          ...styles.bandPill,
          color: `var(--mp-${tone})`,
          borderColor: `var(--mp-${tone}-line)`,
          backgroundColor: `var(--mp-${tone}-soft)`,
        }}
      >
        {pill}
      </span>
      <span style={styles.bandRule} />
    </div>
  );
}

const styles: Record<string, React.CSSProperties> = {
  pane: {
    display: "flex",
    flexDirection: "column",
    gap: "var(--space-4)",
    padding: "var(--space-5)",
    border: "1px solid var(--reports-rule)",
    borderRadius: "var(--radius-lg)",
    background: "var(--reports-reading-surface)",
    boxShadow: "var(--reports-section-shadow)",
    minWidth: 0,
  },
  header: {
    display: "flex",
    alignItems: "flex-start",
    justifyContent: "space-between",
    gap: "var(--space-4)",
    flexWrap: "wrap",
    paddingBottom: "var(--space-4)",
    borderBottom: "1px solid var(--reports-rule-strong)",
    minWidth: 0,
  },
  headerText: {
    display: "flex",
    flexDirection: "column",
    gap: 4,
    minWidth: 0,
  },
  eyebrow: {
    color: "var(--mp-mute)",
    fontSize: "var(--font-size-xs)",
    fontWeight: 700,
    letterSpacing: "0.08em",
    textTransform: "uppercase",
  },
  title: {
    margin: 0,
    color: "var(--mp-ink)",
    fontSize: "var(--font-size-2xl)",
    fontWeight: 500,
    lineHeight: 1.2,
    overflowWrap: "anywhere",
  },
  headerMeta: {
    display: "flex",
    alignItems: "center",
    gap: 6,
    flexWrap: "wrap",
    minWidth: 0,
  },
  type: {
    color: "var(--mp-mute)",
    fontSize: "var(--font-size-xs)",
    overflowWrap: "anywhere",
  },
  headerBadges: {
    display: "flex",
    alignItems: "center",
    gap: "var(--space-2)",
    flexWrap: "wrap",
    justifyContent: "flex-end",
  },
  body: {
    display: "flex",
    flexDirection: "column",
    gap: "var(--space-4)",
    minWidth: 0,
  },
  banner: {
    display: "flex",
    gap: "var(--space-3)",
    alignItems: "flex-start",
    borderWidth: 1,
    borderStyle: "solid",
    borderColor: "var(--reports-rule)",
    borderRadius: "var(--radius-md)",
    padding: "var(--space-3) var(--space-4)",
    minWidth: 0,
  },
  bannerIcon: {
    flexShrink: 0,
    marginTop: 1,
  },
  bannerText: {
    margin: 0,
    color: "var(--mp-ink-2)",
    fontSize: "var(--font-size-sm)",
    lineHeight: 1.6,
  },
  roles: {
    display: "flex",
    flexDirection: "column",
    gap: "var(--space-4)",
    minWidth: 0,
  },
  bandHead: {
    display: "flex",
    alignItems: "center",
    gap: "var(--space-2)",
    minWidth: 0,
  },
  bandTitle: {
    color: "var(--mp-ink)",
    fontSize: "var(--font-size-sm)",
    fontWeight: 700,
    letterSpacing: "0.06em",
    textTransform: "uppercase",
  },
  bandPill: {
    fontSize: "var(--font-size-xs)",
    fontWeight: 700,
    letterSpacing: "0.08em",
    textTransform: "uppercase",
    border: "1px solid var(--mp-accent-line)",
    borderRadius: 999,
    padding: "1px 8px",
  },
  bandRule: {
    flex: 1,
    height: 1,
    backgroundColor: "var(--reports-rule-strong)",
  },
  contextBand: {
    display: "flex",
    flexDirection: "column",
    gap: "var(--space-3)",
    borderRadius: "var(--radius-md)",
    padding: "var(--space-4)",
    background: "var(--reports-soft-surface)",
    border: "1px solid var(--reports-rule)",
    minWidth: 0,
  },
  contextBandHead: {
    display: "flex",
    alignItems: "center",
    gap: "var(--space-2)",
    flexWrap: "wrap",
    minWidth: 0,
  },
  contextBandTitle: {
    color: "var(--mp-mute)",
    fontSize: "var(--font-size-sm)",
    fontWeight: 700,
    letterSpacing: "0.06em",
    textTransform: "uppercase",
  },
  secondaryPill: {
    color: "var(--mp-mute)",
    fontSize: "var(--font-size-xs)",
    fontWeight: 700,
    letterSpacing: "0.08em",
    textTransform: "uppercase",
    border: "1px solid var(--reports-rule-strong)",
    borderRadius: 999,
    padding: "1px 8px",
  },
  bandSpacer: {
    flex: 1,
  },
  contextGrid: {
    display: "grid",
    gridTemplateColumns: "repeat(auto-fit, minmax(230px, 1fr))",
    gap: "var(--space-3)",
    alignItems: "start",
    minWidth: 0,
  },
};
