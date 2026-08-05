import { useLayoutEffect, useMemo, useRef, useState } from "react";
import type { CSSProperties } from "react";
import type { MarketMoodAxisValueFormat } from "../../types/marketMood";
import { formatAxisValue } from "./marketMoodHelpers";

export interface MarketMoodComparisonSeries {
  key: string;
  label: string;
  axisValueFormat: MarketMoodAxisValueFormat;
  unitLabel: string | null;
  neutralScale: boolean;
  color: string;
  points: Array<{
    date: string;
    value: number | null;
    valueLabel: string | null;
  }>;
}

interface MarketMoodComparisonChartProps {
  series: MarketMoodComparisonSeries[];
  height?: number;
}

const PAD_T = 14;
const PAD_B = 22;
const PAD_L = 26;
const PAD_R = 8;

type ChartPoint = {
  date: string;
  dateMs: number;
  value: number;
  valueLabel: string | null;
};

type OverlaySeries = Omit<MarketMoodComparisonSeries, "points"> & {
  points: Array<{ x: number; y: number | null; point: ChartPoint | null }>;
  path: string;
};

export default function MarketMoodComparisonChart({
  series,
  height = 238,
}: MarketMoodComparisonChartProps) {
  const wrapRef = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(560);
  const [hoverIdx, setHoverIdx] = useState<number | null>(null);

  useLayoutEffect(() => {
    const element = wrapRef.current;
    if (!element) return;
    const update = () => setWidth(Math.max(180, Math.round(element.clientWidth)));
    update();
    const observer = new ResizeObserver(update);
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  const visibleWindowStartMs = useMemo(() => {
    const now = new Date();
    return Date.UTC(now.getUTCFullYear() - 1, now.getUTCMonth(), now.getUTCDate());
  }, []);

  const preparedSeries = useMemo(
    () => series.map((item) => ({
      ...item,
      points: item.points
        .map((point) => ({ ...point, dateMs: parseDateMs(point.date) }))
        .filter((point): point is ChartPoint => (
          point.dateMs != null &&
          point.dateMs >= visibleWindowStartMs &&
          point.value != null &&
          Number.isFinite(point.value)
        )),
    })).filter((item) => item.points.length > 0),
    [series, visibleWindowStartMs],
  );

  const dates = useMemo(() => {
    const byDate = new Map<string, number>();
    for (const item of preparedSeries) {
      for (const point of item.points) byDate.set(point.date, point.dateMs);
    }
    return [...byDate.entries()]
      .sort((a, b) => a[1] - b[1])
      .map(([date, dateMs]) => ({ date, dateMs }));
  }, [preparedSeries]);

  const geometry = useMemo(() => {
    if (dates.length < 2 || preparedSeries.length === 0) return null;
    const innerW = width - PAD_L - PAD_R;
    const innerH = height - PAD_T - PAD_B;
    const firstDateMs = dates[0].dateMs;
    const lastDateMs = dates[dates.length - 1].dateMs;
    const dateSpan = Math.max(1, lastDateMs - firstDateMs);
    const xOf = (dateMs: number) => PAD_L + ((dateMs - firstDateMs) / dateSpan) * innerW;
    const yOf = (relativeValue: number) => PAD_T + (1 - relativeValue / 100) * innerH;
    const overlaySeries: OverlaySeries[] = preparedSeries.map((item) => {
      const values = item.points.map((point) => point.value);
      let min = Math.min(...values);
      let max = Math.max(...values);
      if (min === max) { min -= 1; max += 1; }
      const byDate = new Map(item.points.map((point) => [point.date, point]));
      const points = dates.map((date) => {
        const point = byDate.get(date.date);
        if (!point) return { x: xOf(date.dateMs), y: null, point: null };
        const relativeValue = ((point.value - min) / (max - min)) * 100;
        return { x: xOf(date.dateMs), y: yOf(relativeValue), point };
      });
      let path = "";
      let connected = false;
      for (const point of points) {
        if (point.y == null) {
          connected = false;
          continue;
        }
        path += `${connected ? "L" : "M"}${point.x.toFixed(1)},${point.y.toFixed(1)} `;
        connected = true;
      }
      return { ...item, points, path: path.trim() };
    });
    return { dates, overlaySeries, xOf };
  }, [dates, height, preparedSeries, width]);

  if (!geometry) {
    const noSeriesSelected = series.length === 0;
    return (
      <div ref={wrapRef} style={{ ...styles.emptyWrap, height }}>
        <span style={styles.emptyTitle}>{noSeriesSelected ? "No series selected" : "No comparable public history"}</span>
        <span style={styles.emptyText}>
          {noSeriesSelected
            ? "Choose one or more public series to compare."
            : "The backend did not provide enough native-scale history for this view."}
        </span>
      </div>
    );
  }

  const onMove = (event: React.MouseEvent<SVGSVGElement>) => {
    const rect = event.currentTarget.getBoundingClientRect();
    setHoverFromClientX(event.clientX, rect.left);
  };

  const onTouchMove = (event: React.TouchEvent<SVGSVGElement>) => {
    const touch = event.touches[0];
    if (!touch) return;
    const rect = event.currentTarget.getBoundingClientRect();
    setHoverFromClientX(touch.clientX, rect.left);
  };

  const setHoverFromClientX = (clientX: number, rectLeft: number) => {
    const px = clientX - rectLeft;
    let best = 0;
    let bestDistance = Infinity;
    geometry.dates.forEach((date, index) => {
      const distance = Math.abs(geometry.xOf(date.dateMs) - px);
      if (distance < bestDistance) {
        best = index;
        bestDistance = distance;
      }
    });
    setHoverIdx(best);
  };

  const onKeyDown = (event: React.KeyboardEvent<SVGSVGElement>) => {
    if (geometry.dates.length === 0) return;
    const current = hoverIdx ?? 0;
    let next = current;
    if (event.key === "ArrowLeft") next = Math.max(0, current - 1);
    if (event.key === "ArrowRight") next = Math.min(geometry.dates.length - 1, current + 1);
    if (event.key === "Home") next = 0;
    if (event.key === "End") next = geometry.dates.length - 1;
    if (next !== current || ["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) {
      event.preventDefault();
      setHoverIdx(next);
    }
  };

  const hoveredDate = hoverIdx == null ? null : geometry.dates[hoverIdx];
  const hoveredX = hoveredDate == null ? null : geometry.xOf(hoveredDate.dateMs);
  const hoveredY = hoveredDate == null
    ? PAD_T
    : Math.min(...geometry.overlaySeries.map((item) => item.points[hoverIdx as number]?.y ?? height - PAD_B));
  const hoveredValueSummary = hoveredDate && hoverIdx != null
    ? geometry.overlaySeries
      .map((item) => {
        const point = item.points[hoverIdx]?.point;
        return point ? `${item.label} ${comparisonPointValue(item, point)}` : null;
      })
      .filter((value): value is string => value != null)
      .join(", ")
    : null;
  const chartAriaLabel = hoveredDate && hoveredValueSummary
    ? `Overlaid public market context comparison. Each series is scaled to its own 12-month low and high, so heights are not comparable between series and are not index levels. ${formatTooltipDate(hoveredDate.date)}: ${hoveredValueSummary}.`
    : "Overlaid public market context comparison. Each series is scaled to its own 12-month low and high, so heights are not comparable between series and are not index levels.";

  return (
    <div ref={wrapRef} style={styles.wrap}>
      <svg
        width={width}
        height={height}
        viewBox={`0 0 ${width} ${height}`}
        role="img"
        aria-label={chartAriaLabel}
        tabIndex={0}
        className="market-mood-chart"
        style={styles.svg}
        onMouseMove={onMove}
        onTouchMove={onTouchMove}
        onKeyDown={onKeyDown}
        onFocus={() => setHoverIdx((current) => current ?? 0)}
        onMouseLeave={() => setHoverIdx(null)}
        onBlur={() => setHoverIdx(null)}
      >
        {[0, 50, 100].map((value) => {
          const y = PAD_T + (1 - value / 100) * (height - PAD_T - PAD_B);
          return (
            <g key={value}>
              <line x1={PAD_L} y1={y} x2={width - PAD_R} y2={y} stroke="var(--mp-rule)" strokeWidth="1" strokeDasharray="2 4" />
              <text x={0} y={y + 4} style={styles.axisText}>{value}</text>
            </g>
          );
        })}

        {geometry.overlaySeries.map((item) => item.path && (
          <path
            key={item.key}
            d={item.path}
            fill="none"
            stroke={item.color}
            strokeWidth="2"
            strokeLinejoin="round"
            strokeLinecap="round"
          />
        ))}

        {hoveredX != null && (
          <line x1={hoveredX} y1={PAD_T} x2={hoveredX} y2={height - PAD_B} stroke="var(--mp-mute)" strokeWidth="1" strokeDasharray="2 3" />
        )}
        {hoveredDate && geometry.overlaySeries.map((item) => {
          const point = item.points[hoverIdx as number];
          return point.y == null ? null : (
            <circle key={item.key} cx={point.x} cy={point.y} r="3.5" fill="var(--mp-card)" stroke={item.color} strokeWidth="2" />
          );
        })}
      </svg>

      <div style={styles.xAxis}>
        <span>{geometry.dates[0].date}</span>
        <span>{geometry.dates[geometry.dates.length - 1].date}</span>
      </div>

      {hoveredDate && (
        <div
          style={{ ...styles.tooltip, left: clampTooltip(hoveredX ?? 0, width), top: Math.max(36, hoveredY) }}
          aria-label={`${formatTooltipDate(hoveredDate.date)} public context values`}
        >
          <span style={styles.tooltipDate}>{formatTooltipDate(hoveredDate.date)}</span>
          {geometry.overlaySeries.map((item) => {
            const point = item.points[hoverIdx as number]?.point;
            if (!point) return null;
            return (
              <span key={item.key} style={styles.tooltipRow}>
                <span style={{ ...styles.tooltipDot, backgroundColor: item.color }} />
                <span style={styles.tooltipLabel}>{item.label}</span>
                <span style={styles.tooltipValue}>{comparisonPointValue(item, point)}</span>
              </span>
            );
          })}
        </div>
      )}

      <div style={styles.legend} aria-label="Compared public indicators">
        {geometry.overlaySeries.map((item) => (
          <span key={item.key} style={styles.legendItem}>
            <span style={{ ...styles.legendLine, backgroundColor: item.color }} />
            {item.label}
          </span>
        ))}
      </div>
    </div>
  );
}

function comparisonPointValue(
  item: Pick<MarketMoodComparisonSeries, "axisValueFormat" | "unitLabel" | "neutralScale">,
  point: ChartPoint,
): string {
  return item.neutralScale
    ? formatAxisValue(point.value, item.axisValueFormat, item.unitLabel, { neutral: true })
    : point.valueLabel ?? formatAxisValue(point.value, item.axisValueFormat, item.unitLabel, { neutral: false });
}

function clampTooltip(x: number, width: number): number {
  const half = 106;
  return Math.max(half, Math.min(width - half, x));
}

function parseDateMs(date: string): number | null {
  const parsed = new Date(`${date}T00:00:00Z`);
  return Number.isNaN(parsed.getTime()) ? null : parsed.getTime();
}

function formatTooltipDate(date: string): string {
  const parsed = parseDateMs(date);
  if (parsed == null) return date;
  return new Date(parsed).toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
    year: "numeric",
    timeZone: "UTC",
  });
}

const styles: Record<string, CSSProperties> = {
  wrap: { position: "relative", width: "100%", minWidth: 0 },
  svg: { display: "block", width: "100%", cursor: "crosshair", overflow: "visible" },
  axisText: { fill: "var(--mp-mute)", fontSize: "var(--font-size-xs)", fontFamily: "var(--mp-font-mono)" },
  xAxis: { display: "flex", justifyContent: "space-between", marginTop: 2, paddingLeft: PAD_L, fontSize: "var(--font-size-xs)", color: "var(--mp-mute)", fontFamily: "var(--mp-font-mono)" },
  legend: { display: "flex", flexWrap: "wrap", gap: "6px 14px", marginTop: 8, color: "var(--mp-mute)", fontSize: "var(--font-size-xs)" },
  legendItem: { display: "inline-flex", alignItems: "center", gap: 5, minWidth: 0 },
  legendLine: { width: 18, height: 3, borderRadius: 999, flexShrink: 0 },
  tooltip: { position: "absolute", transform: "translate(-50%, -100%)", display: "flex", flexDirection: "column", gap: 2, padding: "8px 10px", minWidth: 176, maxWidth: "calc(100% - 8px)", backgroundColor: "var(--mp-ink)", color: "var(--mp-card)", borderRadius: "var(--radius-sm)", pointerEvents: "none", zIndex: 5, boxShadow: "0 10px 24px rgba(15, 23, 42, 0.24)" },
  tooltipDate: { fontSize: "var(--font-size-xs)", color: "color-mix(in srgb, var(--mp-card) 76%, transparent)" },
  tooltipRow: { display: "grid", gridTemplateColumns: "8px minmax(80px, 1fr) auto", gap: 5, alignItems: "center", fontSize: "var(--font-size-xs)" },
  tooltipDot: { width: 7, height: 7, borderRadius: 999 },
  tooltipLabel: { minWidth: 0, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap", color: "color-mix(in srgb, var(--mp-card) 82%, transparent)" },
  tooltipValue: { color: "var(--mp-card)", fontWeight: 700, fontFamily: "var(--mp-font-mono)", textAlign: "right" },
  emptyWrap: { width: "100%", display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center", gap: 4, textAlign: "center", padding: "var(--space-4)", border: "1px dashed var(--mp-rule)", borderRadius: "var(--radius-sm)", backgroundColor: "var(--mp-paper-2)" },
  emptyTitle: { fontSize: "var(--font-size-sm)", color: "var(--mp-ink-2)", fontWeight: 700 },
  emptyText: { maxWidth: 360, fontSize: "var(--font-size-xs)", color: "var(--mp-mute)", lineHeight: 1.45 },
};
