import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { AccountDetailAccountRead, AccountSelectorHealthState } from "../types/accountDetails";
import { AccountSelectorItem } from "./AccountDetailsPage";

afterEach(cleanup);

const baseAccount: AccountDetailAccountRead = {
  account_reference: "opaque-account-reference",
  display_label: "Synthetic Brokerage",
  account_kind_label: "Taxable brokerage",
  selector_health_state: null,
  source_kind: "snaptrade",
  source_label: "SnapTrade",
  connection_status_label: "Connected",
  last_successful_sync_label: "Synced just now",
  privacy_display_mode: "amounts_hidden",
  broker_snapshot_freshness: {
    freshness_scope: "broker_snapshot",
    status: "fresh",
    as_of_label: "As of today",
    display_label: "Fresh",
    reason_codes: [],
    is_blocking: false,
  },
  market_quote_freshness: null,
  portfolio_shape: { stock_position_count: 2, option_position_count: 1 },
  cash_state: "unavailable",
  cash_state_label: "Cash state unavailable",
  total_value_label: "Total value hidden",
  cash_label: "Cash hidden",
  stock_etf_exposure_label: "Stock/ETF exposure hidden",
  options_exposure_label: "Options exposure hidden",
  collateral_usage_label: "Collateral usage hidden",
  scope_roles: ["included_in_scope"],
  account_level_feasibility_evaluated: false,
  readiness_caveats: [],
  caveat_codes: [],
};

function renderSelector(
  selector_health_state: AccountSelectorHealthState | null = null,
  selected = false,
) {
  return render(
    <AccountSelectorItem
      acc={{ ...baseAccount, selector_health_state }}
      selected={selected}
      onSelect={() => undefined}
    />,
  );
}

describe("Account Details selector cards", () => {
  it("renders a healthy card as account name and kind only", () => {
    renderSelector();

    const button = screen.getByRole("button");
    expect(button.textContent).toBe("Synthetic BrokerageTaxable brokerage");
    expect(button.textContent).not.toContain("SnapTrade");
    expect(button.textContent).not.toContain("Connected");
    expect(button.textContent).not.toContain("Total value hidden");
    expect(button.textContent).not.toContain("included_in_scope");
  });

  it("keeps removal controls out of the Account Details selector surface", () => {
    renderSelector();

    expect(screen.queryByRole("button", { name: "Remove from Portfolio Copilot" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Remove account" })).toBeNull();
  });

  it.each([
    ["reconnect", "Reconnect"],
    ["unavailable", "Unavailable"],
    ["sync_issue", "Sync issue"],
    ["snapshot_stale", "Snapshot stale"],
  ] as const)("maps %s to one approved quiet badge", (state, label) => {
    renderSelector(state);

    const button = screen.getByRole("button");
    expect(screen.getAllByText(label)).toHaveLength(1);
    expect(button.textContent).toContain(label);
    expect(button.textContent).not.toContain(state);
    expect(button.textContent).not.toContain("SnapTrade");
    expect(button.textContent).not.toContain("Connected");
  });

  it("keeps the selected state exposed through aria-pressed", () => {
    renderSelector(null, true);

    expect(screen.getByRole("button").getAttribute("aria-pressed")).toBe("true");
  });
});
