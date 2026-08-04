/**
 * ReportProse — render pre-sanitized report narrative as readable prose.
 *
 * Its input is the frozen `role_sections[].section_markdown` projection, which
 * is validated and sanitized server-side (no advice/execution wording, no
 * private values, no generated metrics). This renderer treats the text as
 * plain prose: it splits
 * blank-line-separated paragraphs and simple `- `/`* `/`• ` bullet lines. It
 * never injects HTML (no dangerouslySetInnerHTML), so React escapes all text.
 * This is the browser containment boundary for model-derived role sections:
 * raw HTML remains text and cannot create DOM elements.
 */
interface ReportProseProps {
  text: string;
  /** Render in the serif display face for the editorial "memo" feel (used by
   *  the primary role narratives). */
  display?: boolean;
}

type Block =
  | { kind: "h"; level: 2 | 3 | 4 | 5 | 6; text: string }
  | { kind: "p"; text: string }
  | { kind: "ul"; items: string[] };

function parseBlocks(text: string): Block[] {
  const lines = text.replace(/\r\n/g, "\n").split("\n");
  const blocks: Block[] = [];
  let paragraph: string[] = [];
  let bullets: string[] = [];

  const flushParagraph = () => {
    if (paragraph.length > 0) {
      blocks.push({ kind: "p", text: paragraph.join(" ").trim() });
      paragraph = [];
    }
  };
  const flushBullets = () => {
    if (bullets.length > 0) {
      blocks.push({ kind: "ul", items: bullets });
      bullets = [];
    }
  };

  for (const raw of lines) {
    const line = raw.trim();
    if (line === "") {
      flushParagraph();
      flushBullets();
      continue;
    }
    const headingMatch = line.match(/^(#{2,6})\s+(.*)$/);
    if (headingMatch) {
      flushParagraph();
      flushBullets();
      blocks.push({ kind: "h", level: headingMatch[1].length as 2 | 3 | 4 | 5 | 6, text: headingMatch[2].trim() });
      continue;
    }
    const bulletMatch = line.match(/^([-*•])\s+(.*)$/);
    if (bulletMatch) {
      flushParagraph();
      bullets.push(bulletMatch[2].trim());
      continue;
    }
    flushBullets();
    paragraph.push(line);
  }
  flushParagraph();
  flushBullets();
  return blocks;
}

export default function ReportProse({ text, display = false }: ReportProseProps) {
  const blocks = parseBlocks(text);
  if (blocks.length === 0) return null;

  const paraStyle: React.CSSProperties = {
    ...styles.paragraph,
    ...(display ? styles.paragraphDisplay : undefined),
  };
  const itemStyle: React.CSSProperties = {
    ...styles.listItem,
    ...(display ? styles.paragraphDisplay : undefined),
  };

  return (
    <div style={styles.prose}>
      {blocks.map((block, index) =>
        block.kind === "h" ? (
          <p key={index} style={block.level <= 3 ? styles.heading : styles.subheading}>
            {block.text}
          </p>
        ) : block.kind === "p" ? (
          <p key={index} style={paraStyle}>
            {block.text}
          </p>
        ) : (
          <ul key={index} style={styles.list}>
            {block.items.map((item, itemIndex) => (
              <li key={itemIndex} style={itemStyle}>
                {item}
              </li>
            ))}
          </ul>
        ),
      )}
    </div>
  );
}

const styles: Record<string, React.CSSProperties> = {
  prose: {
    display: "flex",
    flexDirection: "column",
    gap: "var(--space-3)",
    minWidth: 0,
  },
  paragraph: {
    margin: 0,
    color: "var(--mp-ink-2)",
    fontSize: "var(--font-size-base)",
    lineHeight: 1.7,
    overflowWrap: "anywhere",
  },
  paragraphDisplay: {
    fontFamily: "var(--mp-font-display)",
    fontSize: "var(--font-size-md)",
    lineHeight: 1.62,
  },
  heading: {
    margin: 0,
    color: "var(--mp-ink)",
    fontSize: "var(--font-size-md)",
    fontWeight: 700,
    lineHeight: 1.35,
  },
  subheading: {
    margin: 0,
    color: "var(--mp-ink-2)",
    fontSize: "var(--font-size-sm)",
    fontWeight: 700,
    lineHeight: 1.4,
  },
  list: {
    margin: 0,
    paddingLeft: "var(--space-5)",
    display: "flex",
    flexDirection: "column",
    gap: "var(--space-2)",
  },
  listItem: {
    color: "var(--mp-ink-2)",
    fontSize: "var(--font-size-base)",
    lineHeight: 1.6,
    overflowWrap: "anywhere",
  },
};
