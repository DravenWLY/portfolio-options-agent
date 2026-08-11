import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { PortfolioSummaryRead } from "../../types/api";
import PortfolioSummaryCard from "./PortfolioSummaryCard";

const mockUseAccountContext = vi.hoisted(() => vi.fn());
const mockUsePortfolioSummary = vi.hoisted(() => vi.fn());

vi.mock("../../context/useAccountContext", () => ({
  useAccountContext: mockUseAccountContext,
}));
vi.mock("../../hooks/usePortfolioSummary", () => ({
  usePortfolioSummary: mockUsePortfolioSummary,
}));

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

const baseSummary: PortfolioSummaryRead = {
  account_id: "synthetic-account",
  as_of: "2026-08-10T12:00:00Z",
  cash_as_of: "2026-08-10T12:00:00Z",
  stock_positions_as_of: "2026-08-10T12:00:00Z",
  option_positions_as_of: "2026-08-10T12:00:00Z",
  latest_snapshot_as_of: "2026-08-10T12:00:00Z",
  total_cash: "1000.00",
  stock_position_count: 2,
  stock_market_value: "5000.00",
  option_position_count: 1,
  long_option_position_count: 1,
  short_option_position_count: 0,
  option_market_value: "250.00",
  total_internal_value: "6250.00",
  other_holding_position_count: 0,
  other_holding_market_value: null,
  total_value_status: "available",
  data_sources: ["synthetic"],
  data_freshness_statuses: ["fresh"],
  broker_data_warnings: [],
};

function renderSummary(summary: PortfolioSummaryRead) {
  mockUseAccountContext.mockReturnValue({
    selectedAccount: { id: "synthetic-account", base_currency: "USD" },
  });
  mockUsePortfolioSummary.mockReturnValue({
    summary,
    status: "success",
    error: null,
    reload: vi.fn(),
  });
  return render(<PortfolioSummaryCard />);
}

describe("PortfolioSummaryCard nullable totals", () => {
  it("renders an available total and distinct other holdings", () => {
    renderSummary({
      ...baseSummary,
      total_internal_value: "6750.50",
      other_holding_position_count: 2,
      other_holding_market_value: "500.50",
    });

    expect(screen.getByText("$6,750.50")).toBeTruthy();
    expect(screen.getByText("Other Holdings")).toBeTruthy();
    expect(screen.getByText("$500.50")).toBeTruthy();
    expect(screen.getByText("2 holdings · not in confirmed cash or Stock/ETF")).toBeTruthy();
    expect(screen.getByText("Other Holdings").parentElement?.querySelector("svg")).toBeTruthy();
  });

  it("omits the Other Holdings tile for a normal zero/zero response", () => {
    renderSummary(baseSummary);

    expect(screen.queryByText("Other Holdings")).toBeNull();
  });

  it("shows a neutral unavailable state for a contradictory holding value", () => {
    renderSummary({
      ...baseSummary,
      other_holding_position_count: 0,
      other_holding_market_value: "12.50",
    });

    expect(screen.getByText("Other Holdings")).toBeTruthy();
    expect(screen.getByText("Value unavailable")).toBeTruthy();
    expect(screen.getByText("Holding count and value are inconsistent.")).toBeTruthy();
  });

  it("renders a neutral unavailable total without NaN", () => {
    renderSummary({
      ...baseSummary,
      total_internal_value: null,
      total_value_status: "unavailable_ambiguous_cash_holding",
    });

    expect(screen.getByText("Total unavailable")).toBeTruthy();
    expect(document.body.textContent).not.toContain("NaN");
  });

  it("does not expose the backend total-value status code", () => {
    const statusCode = "unavailable_missing_holding_value";
    renderSummary({
      ...baseSummary,
      total_internal_value: null,
      total_value_status: statusCode,
    });

    expect(document.body.textContent).not.toContain(statusCode);
  });
});
