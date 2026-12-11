"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import Link from "next/link";
import { useTranslation } from "react-i18next";
import { isImeComposing } from "@/lib/ime";
import { isApiError } from "@/shared/api/errors";
import { Button } from "@/shared/ui/Button";
import { Dialog } from "@/shared/ui/Dialog";
import { Field } from "@/shared/ui/Field";
import { InlineAlert } from "@/shared/ui/InlineAlert";
import { settingsAnchorHref } from "../navigation/settings-nav";
import { useSettings } from "../store/SettingsStore";
import { changeVault, desktopVault, readVaultStatus, type VaultOperation, type VaultStatus } from "../vault-client";

const fieldClass = "min-h-11 w-full rounded-lg border border-border bg-background px-3 text-base text-foreground focus-visible:outline focus-visible:outline-2 focus-visible:outline-ring forced-colors:focus-visible:outline-[Highlight]";

const groupPages: Record<string, string> = {
  "vault.group.models": "connections",
  "vault.group.reminders": "sync",
  "vault.group.webdav": "sync",
  "vault.group.parsing": "knowledge",
  "vault.group.rerank": "knowledge",
};

function issueGroup(file: string) {
  const name = file.split(/[\\/]/).at(-1)?.replace(/\.json$/, "");
  switch (name) {
    case "model_catalog": case "settings_draft": return "vault.group.models";
    case "due_reminders": return "vault.group.reminders";
    case "webdav_sync": return "vault.group.webdav";
    case "document_parsing": return "vault.group.parsing";
    case "llamaindex": return "vault.group.rerank";
    case "kb_config": case "lightrag_server": return "vault.group.knowledge";
    case "auth_secret": return "vault.group.signing";
    default: return "vault.group.other";
  }
}

export default function VaultPanel({ management }: { management: boolean }) {
  const { t } = useTranslation();
  const { saving, applying } = useSettings();
  const [status, setStatus] = useState<VaultStatus | null>(null);
  const [mode, setMode] = useState<"manage" | VaultOperation | null>(null);
  const [readFailed, setReadFailed] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const resetKid = useRef<string | null>(null);
  const inFlight = useRef(false);

  const dialogOpen = mode !== null;

  useEffect(() => {
    if (saving || applying) return;
    const abort = new AbortController();
    void readVaultStatus(abort.signal).then((value) => {
      if (!abort.signal.aborted) { setStatus(value); setReadFailed(false); }
    }).catch(() => { if (!abort.signal.aborted) setReadFailed(true); });
    return () => abort.abort();
  }, [saving, applying, dialogOpen]);

  useEffect(() => {
    const required = () => setMode((current) => current ?? "manage");
    window.addEventListener("lucern:vault-required", required);
    return () => window.removeEventListener("lucern:vault-required", required);
  }, []);

  const issues = status?.issues ?? [];
  const groups = [...new Set(issues.map((issue) => issueGroup(issue.file)))];
  const close = () => { setMode(null); setError(""); };
  const choose = (next: VaultOperation) => {
    if (next === "reset") resetKid.current = status?.kid ?? null;
    setError("");
    setNotice("");
    setMode(next);
  };

  async function mutate(operation: VaultOperation, phrase = "") {
    if (inFlight.current) return;
    inFlight.current = true;
    setBusy(true);
    setError("");
    try {
      const result = await changeVault(operation, phrase, resetKid.current);
      setStatus(result);
      if (result.status !== "unlocked") {
        setError("vault.unlockFailed");
        return;
      }
      setMode(null);
      setNotice(operation === "reset" ? "vault.resetDone" : "vault.ready");
    } catch (cause) {
      setError(isApiError(cause) && cause.status === 429 ? "vault.rateLimited" : "vault.unlockFailed");
    } finally {
      inFlight.current = false;
      setBusy(false);
    }
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!mode || mode === "manage") return;
    const form = event.currentTarget;
    const fields = new FormData(form);
    if (mode === "reset" && (!resetKid.current || fields.get("kid") !== resetKid.current)) {
      setError("vault.idMismatch");
      return;
    }
    const phrase = String(fields.get("passphrase") ?? "");
    if (mode !== "unlock" && phrase !== fields.get("repeat")) {
      setError("vault.phraseMismatch");
      return;
    }
    form.reset();
    void mutate(mode, phrase);
  }

  const open = () => { setError(""); setNotice(""); setMode("manage"); };
  const checkStatus = async () => {
    setError("");
    try { setStatus(await readVaultStatus()); } catch { setError("vault.readFailed"); }
  };
  const action = (op: VaultOperation, label: string) =>
    <Button className="min-h-11" variant={op === "reset" ? "danger" : "secondary"} disabled={busy}
      onClick={() => op === "retry" ? void mutate(op) : choose(op)}>{t(label)}</Button>;

  if (!management && !issues.length && !mode && !notice) return null;
  return (
    <div className="mb-4 space-y-2">
      {issues.length > 0 && (
        <InlineAlert tone="warning" title={t("vault.attention")}>
          <ul className="flex flex-wrap gap-x-4">
            {groups.map((group) => (
              <li key={group}>
                {groupPages[group] ? (
                  <Link href={settingsAnchorHref(groupPages[group])} className="inline-flex min-h-11 items-center underline underline-offset-2 focus-visible:outline focus-visible:outline-2 forced-colors:focus-visible:outline-[Highlight]">
                    {t(group)}
                  </Link>
                ) : <span className="inline-flex min-h-11 items-center">{t(group)}</span>}
              </li>
            ))}
          </ul>
          <Button className="mt-2 min-h-11" variant="secondary" onClick={open}>{t("vault.manage")}</Button>
        </InlineAlert>
      )}
      {management && !issues.length && <Button className="min-h-11" variant="secondary" onClick={open}>{t("vault.manage")}</Button>}
      {notice && <p role="status" className="text-sm text-muted-foreground">{t(notice)}</p>}
      <Dialog open={mode !== null} onClose={close} title={t("vault.title")} closeLabel={t("vault.close")} busy={busy}>
        {mode === "manage" && (
          <div className="space-y-3">
            <p className="text-sm text-foreground">
              {t(status ? `vault.state.${status.status}` : readFailed ? "vault.readFailed" : "vault.reading")}
            </p>
            <div className="flex flex-wrap gap-2">
              {!status && readFailed && <Button className="min-h-11" onClick={() => void checkStatus()}>{t("vault.refresh")}</Button>}
              {status?.status === "locked" && status.slots.includes("passphrase") && action("unlock", "vault.unlock")}
              {status && status.status !== "unlocked" && desktopVault() && action("retry", "vault.retryKeychain")}
              {status && status.status !== "locked" && action("passphrase", status.slots.includes("passphrase") ? "vault.changePhrase" : "vault.setPhrase")}
              {status?.kid && action("reset", "vault.reset")}
            </div>
          </div>
        )}
        {mode && mode !== "manage" && mode !== "retry" && (
          <form key={mode} className="grid gap-4" onSubmit={submit} onKeyDown={(event) => {
            if (event.key === "Enter" && isImeComposing(event)) event.preventDefault();
          }}>
            {mode === "reset" && (
              <>
                <InlineAlert tone="warning">{t("vault.resetWarning")}</InlineAlert>
                <Field label={t("vault.confirmId", { kid: resetKid.current })}>
                  <input name="kid" autoComplete="off" spellCheck={false} required className={fieldClass} />
                </Field>
              </>
            )}
            <Field label={t(mode === "unlock" ? "vault.phrase" : "vault.newPhrase")}>
              <input name="passphrase" type="password" autoComplete={mode === "unlock" ? "current-password" : "new-password"}
                minLength={mode === "unlock" ? undefined : 8} maxLength={4096} required className={fieldClass} />
            </Field>
            {mode !== "unlock" && <Field label={t("vault.repeatPhrase")}>
              <input name="repeat" type="password" autoComplete="new-password" minLength={8} maxLength={4096} required className={fieldClass} />
            </Field>}
            <div className="flex flex-wrap gap-2">
              <Button className="min-h-11" type="submit" variant={mode === "reset" ? "danger" : "primary"} loading={busy}>
                {t(mode === "unlock" ? "vault.unlock" : mode === "reset" ? "vault.reset" : "vault.savePhrase")}
              </Button>
              <Button className="min-h-11" variant="secondary" disabled={busy} onClick={close}>{t("vault.cancel")}</Button>
            </div>
          </form>
        )}
        {error && <p role="alert" className="mt-3 text-sm text-destructive">{t(error)}</p>}
      </Dialog>
    </div>
  );
}
