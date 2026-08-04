/**
 * ReportProvenance — the saved scope and source attribution behind a report.
 *
 * P36-T7 reduced this to genuine source information only. The reader-facing
 * audit disclosure (report state, run status, provider mode, synthesis author,
 * evidence schema version, warning codes) and the keys-only "evidence cited"
 * chips were removed: they are audit vocabulary, not report content. As-of
 * times remain on the trust strip at the top of the report.
 *
 * Everything here is read from the saved record; nothing is inferred from
 * current state, and no identifier, code, or raw value is rendered.
 */
import ReportScopeSummary from "./ReportScopeSummary";
import ReportPublicEvidenceAttribution from "./ReportPublicEvidenceAttribution";
import type { ReportScopeMetadataRead } from "../../types/tradeReview";
import type { ReportPublicEvidenceAttributionRead } from "../../types/api";

interface ReportProvenanceProps {
  scope: ReportScopeMetadataRead | null;
  /** Sanitized SEC EDGAR company-profile attribution, or null. Backend-owned. */
  publicEvidenceAttribution: ReportPublicEvidenceAttributionRead | null;
}

export default function ReportProvenance({
  scope,
  publicEvidenceAttribution,
}: ReportProvenanceProps) {
  return (
    <section style={styles.wrap} aria-label="Report scope and sources">
      <h3 style={styles.headingText}>Scope &amp; sources</h3>
      <p style={styles.note}>
        Scope, freshness, and caveats are read from this saved report only. The
        current account selector does not expand, narrow, or rename them.
      </p>

      <ReportScopeSummary
        scope={scope}
        unavailableText="This report does not include a saved evidence snapshot, so no Agent Team report can be generated from it."
      />

      <ReportPublicEvidenceAttribution attribution={publicEvidenceAttribution} />
    </section>
  );
}

const styles: Record<string, React.CSSProperties> = {
  wrap: {
    display: "flex",
    flexDirection: "column",
    gap: "var(--space-3)",
    border: "1px solid var(--reports-rule)",
    borderRadius: "var(--radius-md)",
    padding: "var(--space-4) var(--space-5)",
    background: "var(--reports-soft-surface)",
    minWidth: 0,
  },
  headingText: {
    margin: 0,
    color: "var(--mp-ink)",
    fontSize: "var(--font-size-md)",
    fontWeight: 600,
  },
  note: {
    margin: 0,
    color: "var(--mp-mute)",
    fontSize: "var(--font-size-xs)",
    lineHeight: 1.6,
  },
};
