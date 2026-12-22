import { useEffect, useRef, useState } from "react";
import { api, ApiError, type Lock, type Suggestion } from "./api";
import type { Translator } from "./i18n";
import { Icon } from "./Icon";
import { LockView, Stakes, VerdictChip } from "./LockView";
import { answerOnly, putBack } from "./text";

export interface Draft { from: number; to: number; original: string; replacement: string; repair?: boolean }

interface ComposerProps {
  draft: Draft;
  model: string | null;
  tr: Translator;
  busy: boolean;
  onText(replacement: string): void;
  onAdd(replacement: string): void;
  onAsk(instruction: string): void;
  onClose(): void;
}

export function Composer({ draft, model, tr, busy, onText, onAdd, onAsk, onClose }: ComposerProps) {
  const { t } = tr;
  const text = draft.replacement;
  const [instruction, setInstruction] = useState("");
  const [lock, setLock] = useState<Lock | null>(null);
  const [failed, setFailed] = useState("");
  const [copied, setCopied] = useState(false);
  const field = useRef<HTMLTextAreaElement>(null);
  const replacement = answerOnly(text, draft.original);

  useEffect(() => field.current?.focus(), []);
  useEffect(() => {
    if (!replacement) return setLock(null);
    let live = true;
    const timer = setTimeout(() => {
      api.guard(draft.original, replacement).then(
        (result) => live && (setLock(result), setFailed("")),
        (error: unknown) => live && (setLock(null), setFailed(error instanceof ApiError ? error.code : "unknown")),
      );
    }, 180);
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [draft.original, replacement]);

  const copy = async () => {
    await navigator.clipboard.writeText(`${t("prompt")}\n\n${draft.original}`);
    setCopied(true);
    setTimeout(() => setCopied(false), 1600);
  };

  return (
    <section className="card composer" aria-label={t(draft.repair ? "repairing" : "newRewrite")}
      onKeyDown={(e) => { if (e.key === "Escape") onClose(); }}>
      <header>
        <h2>{t(draft.repair ? "repairing" : "newRewrite")}</h2>
        <button className="round" onClick={onClose} aria-label={t("close")}><Icon name="cross" /></button>
      </header>
      {!lock && <p className="passage">{draft.original}</p>}
      <button className="quiet-button" onClick={copy}>
        <Icon name={copied ? "check" : "copy"} />{t(copied ? "copied" : "copyPrompt")}
      </button>
      {model && (
        <form className="ask" onSubmit={(e) => (e.preventDefault(), onAsk(instruction || t("instruction")))}>
          <input value={instruction} maxLength={500} placeholder={t("instruction")} aria-label={t("instruction")}
            onChange={(e) => setInstruction(e.target.value)} />
          <button disabled={busy}>{t("askModel", { model })}</button>
        </form>
      )}
      <textarea ref={field} rows={5} value={text} maxLength={12000} placeholder={t("pasteHere")}
        aria-label={t("rewritten")} onChange={(e) => onText(e.target.value)} />
      <div aria-live="polite">
        {failed && <p className="failure"><Icon name="warn" />{tr.failure(failed)}</p>}
        {lock && (
          <>
            <VerdictChip verdict={lock.verdict} tr={tr} />
            <LockView lock={lock} before={draft.original} after={replacement} tr={tr} />
          </>
        )}
      </div>
      <footer>
        <button className={lock?.verdict === "blocked" ? undefined : "primary"} disabled={busy || !replacement || replacement === draft.original} onClick={() => onAdd(replacement)}>
          {t("addRewrite")}
        </button>
      </footer>
    </section>
  );
}

interface ListProps {
  items: Suggestion[];
  active: string | null;
  tr: Translator;
  busy: boolean;
  onOpen(item: Suggestion): void;
  onAccept(item: Suggestion): void;
  onDismiss(item: Suggestion): void;
  onRepair(item: Suggestion): void;
  onPutBack(item: Suggestion, replacement: string): void;
  onLocate(item: Suggestion): void;
}

export function RewriteList({ items, active, tr, busy, onOpen, onAccept, onDismiss, onRepair, onPutBack, onLocate }: ListProps) {
  const { t } = tr;
  return (
    <ul className="cards">
      {items.map((item) => {
        const open = item.id === active;
        const { verdict } = item.lock;
        const fixed = verdict === "blocked" ? putBack(item.original, item.replacement, item.lock.before, item.lock.after) : null;
        // When only the facts differ, putting them back would leave nothing to accept.
        const right = fixed === item.original ? null : fixed;
        return (
          <li key={item.id} id={`rewrite-${item.id}`} className={`card ${open ? "open" : ""}`}>
            <button className="card-head" aria-expanded={open} onClick={() => onOpen(item)}>
              <span className="chips">
                <VerdictChip verdict={verdict} tr={tr} />
                {item.source === "model" && <span className="tag">{t("aiMade")}</span>}
                {item.source === "crossref" && <span className="tag">Crossref</span>}
              </span>
              {!open && <Stakes lock={item.lock} before={item.original} after={item.replacement} tr={tr} />}
              {!open && <span className="snippet">{item.replacement}</span>}
            </button>
            {open && (
              <>
                <LockView lock={item.lock} before={item.original} after={item.replacement} tr={tr} />
                {item.note && <p className="note">{item.note}</p>}
                <footer>
                  {verdict === "blocked" ? (
                    <>
                      {right !== null && (
                        <button className="primary" disabled={busy} onClick={() => onPutBack(item, right)}><Icon name="lock" />{t("putBack")}</button>
                      )}
                      <button className={right === null ? "primary" : undefined} disabled={busy} onClick={() => onRepair(item)}><Icon name="pen" />{t("repair")}</button>
                    </>
                  ) : (
                    <button className="primary" disabled={busy} onClick={() => onAccept(item)}>
                      <Icon name="check" />{t(verdict === "confirm" ? "acceptChecked" : "accept")}
                    </button>
                  )}
                  <button disabled={busy} onClick={() => onDismiss(item)}>{t("dismiss")}</button>
                  <button className="round locate" aria-label={t("text")} onClick={() => onLocate(item)}><Icon name="text" /></button>
                </footer>
              </>
            )}
          </li>
        );
      })}
    </ul>
  );
}
