/**
 * Projected analyst section for the Reports reader.
 *
 * It intentionally accepts only the frozen AgentTeamReportRead projection.
 * Empty sections are filtered by the parent, so this component never turns a
 * withheld role into a warning, audit panel, or placeholder.
 */
import type { AgentTeamReportRoleSectionRead } from "../../types/api";
import ReportProse from "./ReportProse";

interface AgentRoleSectionProps {
  role: AgentTeamReportRoleSectionRead;
  variant?: "primary" | "context";
}

export default function AgentRoleSection({ role, variant = "primary" }: AgentRoleSectionProps) {
  const markdown = role.section_markdown?.trim();
  if (!markdown) return null;

  return (
    <article style={variant === "context" ? styles.context : styles.primary} aria-label={`${role.display_name} analysis`}>
      {/* h3: the report title is the page's h2 and the band headers are
          non-heading labels, so role names are the next real heading level.
          They must not skip to h4 or fall below "Scope & sources" (also h3). */}
      <h3 className={variant === "primary" ? "mp-display" : undefined} style={variant === "primary" ? styles.primaryName : styles.contextName}>
        {role.display_name}
      </h3>
      <ReportProse text={markdown} display={variant === "primary"} />
    </article>
  );
}

const styles: Record<string, React.CSSProperties> = {
  primary: {
    display: "flex",
    flexDirection: "column",
    gap: "var(--space-3)",
    borderLeft: "3px solid var(--mp-accent)",
    padding: "var(--space-3) 0 var(--space-3) var(--space-4)",
    minWidth: 0,
  },
  primaryName: {
    margin: 0,
    color: "var(--mp-ink)",
    fontSize: "var(--font-size-lg)",
    fontWeight: 500,
    lineHeight: 1.2,
  },
  context: {
    display: "flex",
    flexDirection: "column",
    gap: "var(--space-2)",
    minWidth: 0,
  },
  contextName: {
    margin: 0,
    color: "var(--mp-ink-2)",
    fontSize: "var(--font-size-sm)",
    fontWeight: 700,
    lineHeight: 1.35,
  },
};
