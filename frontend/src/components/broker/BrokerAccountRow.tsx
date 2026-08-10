import { useEffect, useId, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { getAccount } from "../../api/accounts";
import { brokerSyncApi } from "../../api/brokerSync";
import { ApiRequestError } from "../../api/client";
import { useAccountContext } from "../../context/useAccountContext";
import type { BrokerAccountPublicRead, BrokerSyncRunPublicRead } from "../../types/api";
import { MpIcon } from "../shared/mp";
import Timestamp from "../shared/Timestamp";
import SyncRunStatus from "./SyncRunStatus";

interface BrokerAccountRowProps {
  account: BrokerAccountPublicRead;
  userId: string;
  onSyncComplete?: () => void;
  onAccountRemoved?: (displayLabel: string) => void;
}

type SyncState =
  | { kind: "idle" }
  | { kind: "syncing" }
  | { kind: "polling"; runId: string }
  | { kind: "done"; run: BrokerSyncRunPublicRead }
  | { kind: "error"; message: string }
  | { kind: "conflict"; message: string };

type RemovalState =
  | { kind: "closed"; error: null }
  | { kind: "confirming"; error: string | null }
  | { kind: "removing"; error: null };

/**
 * BrokerAccountRow — shows per-broker-account status and sync controls.
 *
 * Safety: no trade execution. Sync is read-only. Credentials never entered here.
 */
export default function BrokerAccountRow({ account, userId, onSyncComplete, onAccountRemoved }: BrokerAccountRowProps) {
  const [syncState, setSyncState] = useState<SyncState>({ kind: "idle" });
  const [removalState, setRemovalState] = useState<RemovalState>({ kind: "closed", error: null });
  const removalTriggerRef = useRef<HTMLButtonElement | null>(null);
  const { setSelectedAccount } = useAccountContext();
  const navigate = useNavigate();

  async function handleSync() {
    setSyncState({ kind: "syncing" });
    try {
      const run = await brokerSyncApi.syncBrokerAccount(userId, account.id);
      setSyncState({ kind: "polling", runId: run.id });
    } catch (err) {
      if (err instanceof ApiRequestError && err.status === 409) {
        setSyncState({ kind: "conflict", message: "Sync already running — wait and try again." });
        return;
      }
      const msg = err instanceof ApiRequestError ? err.detail : err instanceof Error ? err.message : "Sync request failed";
      setSyncState({ kind: "error", message: msg });
    }
  }

  function handleSyncComplete(run: BrokerSyncRunPublicRead) {
    setSyncState({ kind: "done", run });
    onSyncComplete?.();
  }

  async function handleViewPortfolio() {
    if (!account.account_id) return;
    try {
      setSelectedAccount(await getAccount(account.account_id));
    } catch {
      setSelectedAccount({
        id: account.account_id,
        user_id: userId,
        broker_name: account.display_name,
        account_type: account.account_type as "taxable_individual" | "roth_ira" | "traditional_ira" | "other",
        display_name: account.display_name,
        base_currency: account.base_currency,
        is_manual: false,
        created_at: account.created_at,
        updated_at: account.updated_at,
        deleted_at: null,
      });
    }
    navigate("/");
  }

  function openRemovalDialog(trigger: HTMLButtonElement) {
    removalTriggerRef.current = trigger;
    setRemovalState({ kind: "confirming", error: null });
  }

  function closeRemovalDialog() {
    if (removalState.kind === "removing") return;
    setRemovalState({ kind: "closed", error: null });
    window.requestAnimationFrame(() => removalTriggerRef.current?.focus());
  }

  async function handleRemove() {
    if (removalState.kind === "removing") return;
    setRemovalState({ kind: "removing", error: null });
    try {
      const response = await brokerSyncApi.removeBrokerAccount(userId, account.account_reference);
      if (response.status !== "removed") {
        throw new Error("Unexpected removal response.");
      }
      setRemovalState({ kind: "closed", error: null });
      window.requestAnimationFrame(() => removalTriggerRef.current?.focus());
      onAccountRemoved?.(account.display_name);
    } catch (err) {
      if (err instanceof ApiRequestError && err.status === 409) {
        setRemovalState({
          kind: "confirming",
          error: "This account can't be removed while Portfolio Copilot is updating or using it for a review. Wait for the activity to finish and try again.",
        });
        return;
      }
      setRemovalState({
        kind: "confirming",
        error: "This account could not be removed right now. Try again later.",
      });
    }
  }

  const freshnessColor = freshnessCssVar(account.data_freshness_status);
  const syncStatusColor = syncStatusCssVar(account.sync_status);

  return (
    <div style={styles.row}>
      <div style={styles.main}>
        <div style={styles.nameRow}>
          <span style={styles.name}>{account.display_name}</span>
          <span style={{ ...styles.chip, color: freshnessColor, borderColor: freshnessColor }}>
            {account.data_freshness_status}
          </span>
          <span style={{ ...styles.chip, color: syncStatusColor, borderColor: syncStatusColor }}>
            {account.sync_status}
          </span>
        </div>
        <div style={styles.meta}>
          <span style={styles.metaItem}>{account.account_type}</span>
          <span style={styles.metaItem}>{account.base_currency}</span>
          {account.last_successful_sync_at ? (
            <Timestamp iso={account.last_successful_sync_at} prefix="Last sync" />
          ) : (
            <span style={styles.metaItem}>Never synced</span>
          )}
        </div>
      </div>

      <div style={styles.actions}>
        {syncState.kind === "idle" || syncState.kind === "error" || syncState.kind === "conflict" || syncState.kind === "done" ? (
          <button style={styles.btn} onClick={handleSync} type="button">
            {syncState.kind === "done" ? "Sync Again" : "Sync Account"}
          </button>
        ) : (
          <button style={{ ...styles.btn, ...styles.btnDisabled }} disabled type="button">
            Syncing…
          </button>
        )}

        {account.account_id && (
          <button style={{ ...styles.btn, ...styles.btnSecondary }} onClick={handleViewPortfolio} type="button">
            View Portfolio →
          </button>
        )}
        <button
          style={styles.btnDanger}
          onClick={(event) => openRemovalDialog(event.currentTarget)}
          type="button"
        >
          <MpIcon name="alert" size={12} />
          Remove from Portfolio Copilot
        </button>
      </div>
      <p style={styles.removalDescription}>
        Stop using this account in portfolio views and future pre-trade checks. Your brokerage account will not be changed.
      </p>

      {syncState.kind === "syncing" && (
        <span style={styles.statusLine} role="status" aria-live="polite">
          <span aria-hidden="true">◌ </span>Requesting sync…
        </span>
      )}
      {syncState.kind === "polling" && (
        <div style={styles.statusLine}>
          <SyncRunStatus
            userId={userId}
            syncRunId={syncState.runId}
            onComplete={handleSyncComplete}
          />
        </div>
      )}
      {syncState.kind === "done" && (
        <div style={styles.statusLine}>
          <SyncRunStatus
            userId={userId}
            syncRunId={syncState.run.id}
          />
        </div>
      )}
      {syncState.kind === "error" && (
        <span style={{ ...styles.statusLine, color: "var(--color-error)" }} role="alert">
          <span aria-hidden="true">⚠ </span>{syncState.message}
        </span>
      )}
      {syncState.kind === "conflict" && (
        <span style={{ ...styles.statusLine, color: "var(--color-stale)" }}>
          {syncState.message}
        </span>
      )}

      {removalState.kind !== "closed" && (
        <BrokerAccountRemovalDialog
          account={account}
          busy={removalState.kind === "removing"}
          error={removalState.error}
          onClose={closeRemovalDialog}
          onConfirm={() => { void handleRemove(); }}
        />
      )}
    </div>
  );
}

export function BrokerAccountRemovalDialog({
  account,
  busy,
  error,
  onClose,
  onConfirm,
}: {
  account: BrokerAccountPublicRead;
  busy: boolean;
  error: string | null;
  onClose: () => void;
  onConfirm: () => void;
}) {
  const dialogRef = useRef<HTMLDivElement>(null);
  const cancelRef = useRef<HTMLButtonElement>(null);
  const initialFocusRef = useRef(true);
  const titleId = useId();
  const bodyId = useId();

  useEffect(() => {
    if (initialFocusRef.current) {
      initialFocusRef.current = false;
      cancelRef.current?.focus();
    }

    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") {
        event.preventDefault();
        if (!busy) onClose();
        return;
      }
      if (event.key !== "Tab") return;
      const focusable = dialogRef.current?.querySelectorAll<HTMLElement>(
        'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])',
      );
      if (!focusable || focusable.length === 0) return;
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    }

    document.addEventListener("keydown", handleKeyDown);
    return () => document.removeEventListener("keydown", handleKeyDown);
  }, [busy, onClose]);

  return (
    <div style={styles.modalBackdrop}>
      <div
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        aria-describedby={bodyId}
        style={styles.modal}
      >
        <div style={styles.modalHeader}>
          <span style={styles.modalKicker}>Remove account</span>
          <h2 id={titleId} style={styles.modalTitle}>Remove {account.display_name} from Portfolio Copilot?</h2>
        </div>
        <div id={bodyId} style={styles.modalBody}>
          <p style={styles.modalParagraph}>
            Current imported balances, positions, and snapshots for this account will be removed from active Portfolio Copilot views and future checks.
          </p>
          <p style={styles.modalParagraph}>
            Existing saved reports will remain available as historical records. Portfolio Copilot will retain a minimal record to prevent this account from being imported again during connection refreshes.
          </p>
          <p style={styles.modalParagraph}>
            This does not close the brokerage account, sell or move assets, revoke broker authorization, disconnect other accounts, or change anything at your brokerage.
          </p>
          <p style={styles.modalParagraph}>This action cannot be undone in this version.</p>
        </div>
        {error && (
          <p style={styles.modalError} role="alert">
            <MpIcon name="alert" size={13} />
            <span>{error}</span>
          </p>
        )}
        <div style={styles.modalActions}>
          <button ref={cancelRef} type="button" style={styles.btnModalCancel} onClick={onClose} disabled={busy}>
            Cancel
          </button>
          <button
            type="button"
            style={styles.btnModalConfirm}
            onClick={onConfirm}
            disabled={busy}
            aria-busy={busy}
          >
            {busy ? "Removing…" : "Remove account"}
          </button>
        </div>
      </div>
    </div>
  );
}

function freshnessCssVar(status: string): string {
  if (status === "fresh") return "var(--color-live)";
  if (status === "stale" || status === "delayed" || status === "cached") return "var(--color-stale)";
  if (status === "error") return "var(--color-error)";
  if (status === "reauth_required") return "var(--color-reauth)";
  return "var(--color-unknown)";
}

function syncStatusCssVar(status: string): string {
  if (status === "succeeded") return "var(--color-live)";
  if (status === "partially_succeeded" || status === "running" || status === "queued") return "var(--color-stale)";
  if (status === "failed") return "var(--color-error)";
  if (status === "cancelled") return "var(--color-text-muted)";
  return "var(--color-unknown)";
}

const styles: Record<string, React.CSSProperties> = {
  row: {
    display: "flex",
    flexDirection: "column",
    gap: "var(--space-2)",
    padding: "var(--space-3) var(--space-4)",
    borderTop: "1px solid var(--color-border-subtle)",
  },
  main: {
    display: "flex",
    flexDirection: "column",
    gap: "var(--space-1)",
  },
  nameRow: {
    display: "flex",
    alignItems: "center",
    gap: "var(--space-2)",
    flexWrap: "wrap",
  },
  name: {
    fontWeight: 600,
    fontSize: "var(--font-size-sm)",
    color: "var(--color-text-primary)",
  },
  chip: {
    fontSize: "var(--font-size-xs)",
    padding: "1px 5px",
    border: "1px solid",
    borderRadius: "var(--radius-sm)",
    fontWeight: 600,
  },
  meta: {
    display: "flex",
    alignItems: "center",
    gap: "var(--space-4)",
    flexWrap: "wrap",
  },
  metaItem: {
    fontSize: "var(--font-size-xs)",
    color: "var(--color-text-muted)",
  },
  actions: {
    display: "flex",
    gap: "var(--space-2)",
    flexWrap: "wrap",
  },
  btn: {
    fontSize: "var(--font-size-xs)",
    padding: "var(--space-1) var(--space-3)",
    border: "1px solid var(--color-accent)",
    borderRadius: "var(--radius-sm)",
    backgroundColor: "transparent",
    color: "var(--color-accent)",
    cursor: "pointer",
    fontWeight: 600,
  },
  btnSecondary: {
    borderColor: "var(--color-border)",
    color: "var(--color-text-secondary)",
  },
  btnDanger: {
    display: "inline-flex",
    alignItems: "center",
    gap: "var(--space-1)",
    fontSize: "var(--font-size-xs)",
    padding: "var(--space-1) var(--space-3)",
    border: "1px solid var(--mp-block)",
    borderRadius: "var(--radius-sm)",
    backgroundColor: "transparent",
    color: "var(--mp-block)",
    cursor: "pointer",
    fontWeight: 600,
  },
  removalDescription: {
    margin: 0,
    fontSize: "var(--font-size-xs)",
    color: "var(--mp-mute)",
    lineHeight: 1.45,
  },
  btnDisabled: {
    opacity: 0.5,
    cursor: "not-allowed",
    borderColor: "var(--color-border)",
    color: "var(--color-text-muted)",
  },
  statusLine: {
    fontSize: "var(--font-size-xs)",
    color: "var(--color-text-muted)",
  },
  modalBackdrop: {
    position: "fixed",
    inset: 0,
    zIndex: 100,
    display: "flex",
    alignItems: "center",
    justifyContent: "center",
    padding: "var(--space-4)",
    backgroundColor: "color-mix(in srgb, var(--mp-ink) 30%, transparent)",
    overflowY: "auto",
  },
  modal: {
    width: "min(100%, 560px)",
    maxHeight: "calc(100vh - 32px)",
    overflowY: "auto",
    display: "flex",
    flexDirection: "column",
    gap: "var(--space-4)",
    padding: "var(--space-5)",
    border: "1px solid var(--mp-rule)",
    borderRadius: "var(--radius-md)",
    backgroundColor: "var(--mp-card)",
    color: "var(--mp-ink)",
    boxShadow: "0 20px 56px color-mix(in srgb, var(--mp-ink) 22%, transparent)",
  },
  modalHeader: { display: "flex", flexDirection: "column", gap: 5 },
  modalKicker: {
    color: "var(--mp-block)",
    fontSize: "var(--font-size-xs)",
    fontWeight: 800,
    letterSpacing: "0.08em",
    textTransform: "uppercase",
  },
  modalTitle: {
    margin: 0,
    color: "var(--mp-ink)",
    fontSize: "var(--font-size-xl)",
    lineHeight: 1.2,
    fontWeight: 800,
  },
  modalBody: { display: "flex", flexDirection: "column", gap: "var(--space-3)" },
  modalParagraph: {
    margin: 0,
    color: "var(--mp-ink-2)",
    fontSize: "var(--font-size-sm)",
    lineHeight: 1.55,
  },
  modalError: {
    display: "flex",
    alignItems: "flex-start",
    gap: 7,
    margin: 0,
    padding: "var(--space-2) var(--space-3)",
    border: "1px solid var(--mp-block)",
    borderRadius: "var(--radius-sm)",
    backgroundColor: "var(--mp-block-soft)",
    color: "var(--mp-block)",
    fontSize: "var(--font-size-sm)",
    lineHeight: 1.45,
  },
  modalActions: { display: "flex", justifyContent: "flex-end", gap: "var(--space-2)", flexWrap: "wrap" },
  btnModalCancel: {
    display: "inline-flex", alignItems: "center", justifyContent: "center", minHeight: 34, padding: "6px 13px",
    border: "1px solid var(--mp-rule)", borderRadius: "var(--radius-sm)", backgroundColor: "var(--mp-card-2)",
    color: "var(--mp-ink-2)", fontFamily: "var(--mp-font-sans)", fontSize: "var(--font-size-sm)", fontWeight: 700, cursor: "pointer",
  },
  btnModalConfirm: {
    display: "inline-flex", alignItems: "center", justifyContent: "center", minHeight: 34, padding: "6px 13px",
    border: "1px solid var(--mp-block)", borderRadius: "var(--radius-sm)", backgroundColor: "var(--mp-block)",
    color: "var(--mp-paper)", fontFamily: "var(--mp-font-sans)", fontSize: "var(--font-size-sm)", fontWeight: 800, cursor: "pointer",
  },
};
