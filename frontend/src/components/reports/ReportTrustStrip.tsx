/**
 * ReportTrustStrip — a compact, always-visible provenance ribbon at the top of a
 * report: the source "snapshot saved" time, the Agent Team "report generated"
 * time (when present), and the saved scope summary.
 *
 * P36-T7 removed the derived public-coverage text ("N of M public analysts
 * contributing" / "Coverage pending"): it is run/status audit vocabulary, not
 * report content. What remains is genuine source and as-of information, on one
 * compact line. Every value is read from the saved record.
 */
import { MpIcon } from "../shared/mp";
import Timestamp from "../shared/Timestamp";
import type { ReportScopeMetadataRead } from "../../types/tradeReview";

interface ReportTrustStripProps {
  createdAt: string;
  reportGeneratedAt: string | null;
  scope: ReportScopeMetadataRead | null;
}

export default function ReportTrustStrip({
  createdAt,
  reportGeneratedAt,
  scope,
}: ReportTrustStripProps) {
  const savedScope = scope?.scope_summary_label ?? "Saved scope unavailable";

  return (
    <div role="note" aria-label="Provenance trust strip" style={styles.strip}>
      <span style={styles.item}>
        <MpIcon name="clock" size={14} style={styles.icon} />
        <Timestamp iso={createdAt} prefix="Snapshot saved" />
      </span>

      {reportGeneratedAt && (
        <span style={styles.item}>
          <MpIcon name="agent" size={14} style={{ ...styles.icon, color: "var(--mp-accent)" }} />
          <Timestamp iso={reportGeneratedAt} prefix="Report generated" />
        </span>
      )}

      <span aria-hidden="true" style={styles.divider} />

      <span style={styles.item}>
        <MpIcon name="lock" size={14} style={styles.icon} />
        <span style={styles.scope}>{savedScope}</span>
      </span>
    </div>
  );
}

const styles: Record<string, React.CSSProperties> = {
  strip: {
    display: "flex",
    flexWrap: "wrap",
    alignItems: "center",
    gap: "8px 16px",
    padding: "var(--space-3) var(--space-4)",
    border: "1px solid var(--reports-rule-strong)",
    borderRadius: "var(--radius-md)",
    background: "var(--reports-trust-surface)",
    minWidth: 0,
  },
  item: {
    display: "inline-flex",
    alignItems: "center",
    gap: 7,
    fontSize: "var(--font-size-sm)",
    color: "var(--mp-ink-2)",
    minWidth: 0,
  },
  icon: {
    color: "var(--mp-mute)",
    flexShrink: 0,
  },
  divider: {
    width: 1,
    height: 13,
    backgroundColor: "var(--reports-rule-strong)",
  },
  scope: {
    overflowWrap: "anywhere",
  },
};
