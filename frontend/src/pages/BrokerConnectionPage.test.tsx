import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { brokerSyncApi } from "../api/brokerSync";
import { AccountContext } from "../context/accountContextDef";
import { useBrokerConnections } from "../hooks/useBrokerConnections";
import type { BrokerAccountPublicRead, BrokerConnectionPublicRead } from "../types/api";
import { BrokerConnectionContent } from "./BrokerConnectionPage";

vi.mock("../hooks/useBrokerConnections", () => ({
  useBrokerConnections: vi.fn(),
}));

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const connection: BrokerConnectionPublicRead = {
  id: "synthetic-connection-1",
  user_id: "user-synthetic-1",
  provider: "synthetic",
  broker_name: "Synthetic Broker",
  connection_status: "connected",
  sync_status: "succeeded",
  data_freshness_status: "fresh",
  last_successful_sync_at: "2026-08-10T12:00:00Z",
  last_attempted_sync_at: null,
  consent_expires_at: null,
  scopes: null,
  created_at: "2026-01-01T00:00:00Z",
  updated_at: "2026-08-10T12:00:00Z",
};

const account: BrokerAccountPublicRead = {
  id: "synthetic-broker-account-id",
  broker_connection_id: connection.id,
  account_reference: "acctref_synthetic_1",
  account_id: "synthetic-account-id",
  display_name: "Synthetic Brokerage",
  account_type: "taxable_individual",
  base_currency: "USD",
  sync_status: "succeeded",
  data_freshness_status: "fresh",
  last_successful_sync_at: "2026-08-10T12:00:00Z",
  created_at: "2026-01-01T00:00:00Z",
  updated_at: "2026-08-10T12:00:00Z",
};

describe("BrokerConnectionContent account removal", () => {
  it("shows the parent success notice, reloads the backend list, and does not splice locally", async () => {
    const reload = vi.fn();
    const accountsByConnection = { [connection.id]: [account] };
    vi.mocked(useBrokerConnections).mockReturnValue({
      connections: [connection],
      accountsByConnection,
      status: "success",
      error: null,
      reload,
    });
    vi.spyOn(brokerSyncApi, "removeBrokerAccount").mockResolvedValue({
      status: "removed",
      message: "Account removed from Portfolio Copilot.",
    });

    render(
      <MemoryRouter>
        <AccountContext.Provider
          value={{
            selectedUser: null,
            selectedAccount: null,
            setSelectedUser: () => undefined,
            setSelectedAccount: () => undefined,
          }}
        >
          <BrokerConnectionContent userId="user-synthetic-1" />
        </AccountContext.Provider>
      </MemoryRouter>,
    );

    fireEvent.click(screen.getByRole("button", { name: "Remove from Portfolio Copilot" }));
    fireEvent.click(screen.getByRole("button", { name: "Remove account" }));

    await waitFor(() => expect(reload).toHaveBeenCalledTimes(1));
    expect(screen.getByRole("status").textContent).toBe(
      "Synthetic Brokerage was removed from Portfolio Copilot. Your brokerage account was not changed.",
    );
    expect(accountsByConnection[connection.id]).toHaveLength(1);
    expect(screen.getByText("Synthetic Brokerage")).toBeTruthy();
  });
});
