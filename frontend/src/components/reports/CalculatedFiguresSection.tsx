import type { CSSProperties } from "react";
import { MpIcon } from "../shared/mp";
import type { AgentTeamReportCalculatedFiguresRead } from "../../types/api";

const CALCULATED_FIGURES_HEADING = "Calculated figures";
const CALCULATED_FIGURES_INTRODUCTION =
  "Every figure below was calculated from the evidence frozen for this review. Both the value and its description are fixed by the system; no analyst model produced or described them.";
const CALCULATED_FIGURES_EMPTY_SENTENCE =
  "No calculated figures were available from the evidence frozen for this review.";

interface CalculatedFiguresSectionProps {
  figures: AgentTeamReportCalculatedFiguresRead;
}

type FigureCells = string[];

type ParsedFigures =
  | {
      kind: "table";
      heading: string;
      introduction: string | null;
      headers: FigureCells;
      rows: FigureCells[];
    }
  | { kind: "empty"; heading: string; emptyText: string }
  | { kind: "invalid" };

function parseTableLine(line: string): FigureCells | null {
  const trimmed = line.trim();
  if (!trimmed.startsWith("|") || !trimmed.endsWith("|")) return null;

  const cells = trimmed.slice(1, -1).split("|");
  if (cells.length !== 3) return null;

  return cells;
}

function isTableRule(cells: FigureCells): boolean {
  return cells.every((cell) => /^:?-{3,}:?$/.test(cell.trim()));
}

function parseFigures(sectionMarkdown: string): ParsedFigures {
  const lines = sectionMarkdown.replace(/\r\n?/g, "\n").split("\n");
  while (lines.length > 0 && lines[lines.length - 1].trim() === "") lines.pop();

  const headingMatch = lines.shift()?.trim().match(/^##\s+(.+?)\s*$/);
  const heading = headingMatch?.[1] ?? null;
  if (heading !== CALCULATED_FIGURES_HEADING || lines.length === 0) {
    return { kind: "invalid" };
  }

  const firstPipeLineIndex = lines.findIndex((line) => line.includes("|"));
  if (firstPipeLineIndex === -1) {
    return lines.length === 1 && lines[0] === CALCULATED_FIGURES_EMPTY_SENTENCE
      ? { kind: "empty", heading, emptyText: lines[0] }
      : { kind: "invalid" };
  }

  const headers = parseTableLine(lines[firstPipeLineIndex]);
  const rule = parseTableLine(lines[firstPipeLineIndex + 1] ?? "");
  if (
    !headers ||
    headers.some((cell) => !cell.trim()) ||
    !rule ||
    !isTableRule(rule)
  ) {
    return { kind: "invalid" };
  }

  const rowLines = lines.slice(firstPipeLineIndex + 2);
  const rows: FigureCells[] = [];
  for (const line of rowLines) {
    if (!line.trim()) return { kind: "invalid" };
    const row = parseTableLine(line);
    if (!row || row.some((cell) => !cell.trim())) return { kind: "invalid" };
    rows.push(row);
  }

  const introduction = lines
    .slice(0, firstPipeLineIndex)
    .filter((line) => line.trim())
    .join("\n")
    .trim();
  if (introduction !== CALCULATED_FIGURES_INTRODUCTION) {
    return { kind: "invalid" };
  }

  return {
    kind: "table",
    heading,
    introduction,
    headers,
    rows,
  };
}

export default function CalculatedFiguresSection({ figures }: CalculatedFiguresSectionProps) {
  const parsed = parseFigures(figures.section_markdown);
  const validRowCount = Number.isInteger(figures.figure_row_count) && figures.figure_row_count >= 0;
  const validEmpty = parsed.kind === "empty" && validRowCount && figures.figure_row_count === 0;
  const validTable =
    parsed.kind === "table" &&
    validRowCount &&
    parsed.rows.length > 0 &&
    parsed.rows.length === figures.figure_row_count;
  const heading = parsed.kind === "invalid" ? null : parsed.heading;

  if (!validEmpty && !validTable) {
    return (
      <section
        style={{ ...styles.section, ...styles.unavailableSection }}
        role="note"
        aria-labelledby="calculated-figures-unavailable-heading"
      >
        <div style={styles.headingRow}>
          <div style={styles.headingGroup}>
            <span aria-hidden="true" style={styles.unavailableIcon}>
              <MpIcon name="info" size={16} />
            </span>
            <h3 id="calculated-figures-unavailable-heading" style={styles.heading}>
              Calculated figures unavailable
            </h3>
          </div>
        </div>
        <p style={styles.emptyText}>Calculated figures are unavailable for this report.</p>
      </section>
    );
  }

  return (
    <section style={styles.section} aria-labelledby="calculated-figures-heading">
      <div style={styles.headingRow}>
        <div style={styles.headingGroup}>
          <span aria-hidden="true" style={styles.headingIcon}>
            <MpIcon name="reports" size={16} />
          </span>
          <h3 id="calculated-figures-heading" style={styles.heading}>
            {heading}
          </h3>
        </div>
        {figures.figure_row_count > 0 && (
          <span style={styles.count}>{figures.figure_row_count} rows</span>
        )}
      </div>

      {parsed.kind === "table" && parsed.introduction && (
        <p style={styles.introduction}>{parsed.introduction}</p>
      )}

      {parsed.kind === "empty" ? (
        <p style={styles.emptyText}>{parsed.emptyText}</p>
      ) : (
        <details className="mp-disclosure" style={styles.details}>
          <summary style={styles.summary}>
            <MpIcon
              name="chevron-r"
              size={12}
              className="mp-disclosure-chevron"
              style={{ color: "var(--mp-mute)", flexShrink: 0 }}
            />
            <span>View calculated figures</span>
            <span style={styles.summaryMeta}>{figures.figure_row_count} rows</span>
          </summary>
          <div
            role="region"
            style={styles.tableViewport}
            tabIndex={0}
            aria-labelledby="calculated-figures-heading"
          >
            <table style={styles.table}>
              <caption style={styles.visuallyHidden}>{heading}</caption>
              <thead>
                <tr>
                  {parsed.headers.map((label, index) => (
                    <th key={`calculated-figure-header-${index}`} scope="col" style={headerStyles[index]}>
                      {label}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {parsed.rows.map((row, index) => (
                  <tr key={`calculated-figure-row-${index}`}>
                    {row.map((cell, cellIndex) => (
                      <td
                        key={`calculated-figure-cell-${index}-${cellIndex}`}
                        style={{
                          ...(cellStyles[cellIndex] ?? styles.figureCell),
                          background:
                            index % 2 === 0
                              ? "var(--reports-reading-surface)"
                              : "var(--reports-soft-surface)",
                        }}
                      >
                        {cell}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
      )}
    </section>
  );
}

const headerCell: CSSProperties = {
  padding: "var(--space-2) var(--space-3)",
  borderBottom: "1px solid var(--reports-rule-strong)",
  background: "var(--reports-soft-surface)",
  color: "var(--mp-mute)",
  fontSize: "var(--font-size-xs)",
  fontWeight: 700,
  letterSpacing: "0.06em",
  textAlign: "left",
  textTransform: "uppercase",
  whiteSpace: "nowrap",
  position: "sticky",
  top: 0,
  zIndex: 2,
};

const bodyCell: CSSProperties = {
  padding: "var(--space-2) var(--space-3)",
  borderBottom: "1px solid var(--reports-rule)",
  verticalAlign: "top",
  overflowWrap: "anywhere",
};

const styles: Record<string, CSSProperties> = {
  section: {
    display: "flex",
    flexDirection: "column",
    gap: "var(--space-3)",
    border: "1px solid var(--reports-rule)",
    borderLeft: "3px solid var(--mp-info)",
    borderRadius: "var(--radius-md)",
    padding: "var(--space-4) var(--space-5)",
    background: "var(--reports-evidence-surface)",
    minWidth: 0,
  },
  unavailableSection: {
    borderLeft: "3px solid var(--mp-mute)",
    background: "var(--reports-reading-surface)",
  },
  headingRow: {
    display: "flex",
    alignItems: "center",
    justifyContent: "space-between",
    gap: "var(--space-3)",
    flexWrap: "wrap",
  },
  headingGroup: {
    display: "flex",
    alignItems: "center",
    gap: "var(--space-2)",
    minWidth: 0,
  },
  headingIcon: {
    display: "inline-flex",
    color: "var(--mp-info)",
    flexShrink: 0,
  },
  unavailableIcon: {
    display: "inline-flex",
    color: "var(--mp-mute)",
    flexShrink: 0,
  },
  heading: {
    margin: 0,
    color: "var(--mp-ink)",
    fontSize: "var(--font-size-md)",
    fontWeight: 700,
    lineHeight: 1.35,
  },
  count: {
    color: "var(--mp-mute)",
    fontSize: "var(--font-size-xs)",
    fontVariantNumeric: "tabular-nums",
    whiteSpace: "nowrap",
  },
  introduction: {
    margin: 0,
    color: "var(--mp-ink-2)",
    fontSize: "var(--font-size-sm)",
    lineHeight: 1.6,
    maxWidth: 920,
  },
  emptyText: {
    margin: 0,
    color: "var(--mp-ink-2)",
    fontSize: "var(--font-size-sm)",
    lineHeight: 1.6,
  },
  details: {
    minWidth: 0,
  },
  summary: {
    display: "flex",
    alignItems: "center",
    justifyContent: "space-between",
    gap: "var(--space-3)",
    cursor: "pointer",
    color: "var(--mp-ink-2)",
    fontSize: "var(--font-size-xs)",
    fontWeight: 700,
    minHeight: 32,
  },
  summaryMeta: {
    color: "var(--mp-mute)",
    fontVariantNumeric: "tabular-nums",
    fontWeight: 500,
  },
  tableViewport: {
    maxWidth: "100%",
    maxHeight: "min(62vh, 620px)",
    overflow: "auto",
    marginTop: "var(--space-3)",
    border: "1px solid var(--reports-rule)",
    borderRadius: "var(--radius-sm)",
    background: "var(--reports-reading-surface)",
  },
  table: {
    width: "100%",
    minWidth: 720,
    borderCollapse: "separate",
    borderSpacing: 0,
    color: "var(--mp-ink-2)",
    fontSize: "var(--font-size-xs)",
    lineHeight: 1.45,
  },
  calculationHeader: {
    ...headerCell,
    minWidth: 220,
    position: "sticky",
    left: 0,
    zIndex: 3,
    boxShadow: "2px 0 5px -3px var(--mp-sticky-edge)",
  },
  figureHeader: {
    ...headerCell,
    minWidth: 300,
  },
  valueHeader: {
    ...headerCell,
    minWidth: 150,
    textAlign: "right",
  },
  calculationCell: {
    ...bodyCell,
    minWidth: 220,
    position: "sticky",
    left: 0,
    zIndex: 2,
    color: "var(--mp-ink-2)",
    background: "var(--reports-reading-surface)",
    boxShadow: "2px 0 5px -3px var(--mp-sticky-edge)",
  },
  figureCell: {
    ...bodyCell,
    minWidth: 300,
  },
  valueCell: {
    ...bodyCell,
    minWidth: 150,
    color: "var(--mp-ink)",
    fontFamily: "var(--mp-font-mono)",
    fontVariantNumeric: "tabular-nums",
    textAlign: "right",
    whiteSpace: "nowrap",
  },
  visuallyHidden: {
    position: "absolute",
    width: 1,
    height: 1,
    padding: 0,
    margin: -1,
    overflow: "hidden",
    clip: "rect(0, 0, 0, 0)",
    whiteSpace: "nowrap",
    border: 0,
  },
};

const headerStyles = [
  styles.calculationHeader,
  styles.figureHeader,
  styles.valueHeader,
];

const cellStyles = [
  styles.calculationCell,
  styles.figureCell,
  styles.valueCell,
];
