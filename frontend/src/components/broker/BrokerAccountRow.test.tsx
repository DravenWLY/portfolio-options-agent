import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { brokerSyncApi } from "../../api/brokerSync";
import { ApiRequestError } from "../../api/client";
import { AccountContext } from "../../context/accountContextDef";
import type { BrokerAccountPublicRead } from "../../types/api";
import BrokerAccountRow from "./BrokerAccountRow";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

const account: BrokerAccountPublicRead = {
  id: "synthetic-broker-account-id",
  broker_connection_id: "synthetic-broker-connection-id",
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

function renderRow(onAccountRemoved?: (displayLabel: string) => void) {
  return render(
    <MemoryRouter>
      <AccountContext.Provider
        value={{
          selectedUser: null,
          selectedAccount: null,
          setSelectedUser: () => undefined,
          setSelectedAccount: () => undefined,
        }}
      >
        <BrokerAccountRow
          account={account}
          userId="user-synthetic-1"
          onAccountRemoved={onAccountRemoved}
        />
      </AccountContext.Provider>
    </MemoryRouter>,
  );
}

describe("BrokerAccountRow account removal", () => {
  it("shows the action only on the imported row and preserves existing controls", () => {
    renderRow();

    expect(screen.getByRole("button", { name: "Remove from Portfolio Copilot" })).toBeTruthy();
    expect(screen.getByText("Stop using this account in portfolio views and future pre-trade checks. Your brokerage account will not be changed.")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Sync Account" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "View Portfolio →" })).toBeTruthy();
    expect(screen.queryByText("synthetic-broker-account-id")).toBeNull();
    expect(screen.queryByText("synthetic-account-id")).toBeNull();
  });

  it("renders the exact confirmation copy without raw identifiers", () => {
    renderRow();
    fireEvent.click(screen.getByRole("button", { name: "Remove from Portfolio Copilot" }));

    const dialog = screen.getByRole("dialog");
    const dialogText = dialog.textContent ?? "";
    expect(dialogText).toContain("Remove Synthetic Brokerage from Portfolio Copilot?");
    expect(dialogText).toContain("Current imported balances, positions, and snapshots for this account will be removed from active Portfolio Copilot views and future checks.");
    expect(dialogText).toContain("Existing saved reports will remain available as historical records. Portfolio Copilot will retain a minimal record to prevent this account from being imported again during connection refreshes.");
    expect(dialogText).toContain("This does not close the brokerage account, sell or move assets, revoke broker authorization, disconnect other accounts, or change anything at your brokerage.");
    expect(dialogText).toContain("This action cannot be undone in this version.");
    const renderedMarkup = dialog.outerHTML;
    for (const rawIdentifier of [
      "acctref_",
      "synthetic-broker-account-id",
      "synthetic-account-id",
      "account_reference",
      "broker_account_id",
      "provider_account_id",
      "provider_id",
      "account_number",
      "account-number",
      "providerAccountId",
      "accountNumber",
    ]) {
      expect(renderedMarkup).not.toContain(rawIdentifier);
    }
    const labelledBy = dialog.getAttribute("aria-labelledby");
    const describedBy = dialog.getAttribute("aria-describedby");
    expect(labelledBy).toBeTruthy();
    expect(describedBy).toBeTruthy();
    expect(document.getElementById(labelledBy ?? "")).toBeTruthy();
    expect(document.getElementById(describedBy ?? "")).toBeTruthy();
    expect(dialog.getAttribute("aria-modal")).toBe("true");
  });

  it("cancels and escapes without a request, returning focus to the trigger", async () => {
    const remove = vi.spyOn(brokerSyncApi, "removeBrokerAccount");
    renderRow();

    const trigger = screen.getByRole("button", { name: "Remove from Portfolio Copilot" });
    fireEvent.click(trigger);
    expect(document.activeElement?.textContent).toBe("Cancel");
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    await waitFor(() => expect(document.activeElement).toBe(trigger));
    expect(remove).not.toHaveBeenCalled();

    fireEvent.click(trigger);
    fireEvent.keyDown(document, { key: "Escape" });
    await waitFor(() => expect(document.activeElement).toBe(trigger));
    expect(remove).not.toHaveBeenCalled();
  });

  it("confirms once and reports success through the parent reload callback", async () => {
    const remove = vi.spyOn(brokerSyncApi, "removeBrokerAccount").mockResolvedValue({
      status: "removed",
      message: "Account removed from Portfolio Copilot.",
    });
    const onAccountRemoved = vi.fn();
    renderRow(onAccountRemoved);

    fireEvent.click(await screen.findByRole("button", { name: "Remove from Portfolio Copilot" }));
    fireEvent.click(screen.getByRole("button", { name: "Remove account" }));

    await waitFor(() => expect(remove).toHaveBeenCalledTimes(1));
    expect(remove).toHaveBeenCalledWith("user-synthetic-1", "acctref_synthetic_1");
    await waitFor(() => expect(onAccountRemoved).toHaveBeenCalledWith("Synthetic Brokerage"));
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("keeps the dialog open with the approved conflict copy", async () => {
    const remove = vi.spyOn(brokerSyncApi, "removeBrokerAccount").mockRejectedValue(
      new ApiRequestError(409, "internal conflict detail"),
    );
    renderRow();

    fireEvent.click(await screen.findByRole("button", { name: "Remove from Portfolio Copilot" }));
    fireEvent.click(screen.getByRole("button", { name: "Remove account" }));

    await waitFor(() => expect(remove).toHaveBeenCalledTimes(1));
    expect(await screen.findByText("This account can't be removed while Portfolio Copilot is updating or using it for a review. Wait for the activity to finish and try again.")).toBeTruthy();
    expect(screen.getByRole("dialog")).toBeTruthy();
    expect(screen.queryByText("internal conflict detail")).toBeNull();
  });

  it("prevents double submit while the removal request is pending", async () => {
    let resolveRemoval: ((value: { status: "removed"; message: string }) => void) | undefined;
    const pendingRemoval = new Promise<{ status: "removed"; message: string }>((resolve) => {
      resolveRemoval = resolve;
    });
    const remove = vi.spyOn(brokerSyncApi, "removeBrokerAccount").mockReturnValue(pendingRemoval);
    renderRow();

    fireEvent.click(await screen.findByRole("button", { name: "Remove from Portfolio Copilot" }));
    fireEvent.click(screen.getByRole("button", { name: "Remove account" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Removing…" })).toBeTruthy());
    expect(remove).toHaveBeenCalledTimes(1);
    expect(screen.getByRole("button", { name: "Removing…" }).hasAttribute("disabled")).toBe(true);
    resolveRemoval?.({ status: "removed", message: "Account removed from Portfolio Copilot." });
  });
});

describe("Broker account removal API", () => {
  it("uses only the user ID and opaque account reference with no body", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ status: "removed", message: "Account removed from Portfolio Copilot." }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await brokerSyncApi.removeBrokerAccount("user-synthetic-1", "acctref/opaque");

    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe("/api/users/user-synthetic-1/account-details/acctref%2Fopaque");
    expect(init.method).toBe("DELETE");
    expect(init.body).toBeUndefined();
  });
});
