import { useEffect, useState } from "react";
import type { Finding, Item, ProjectApi, Version } from "./api";
import type { Translator } from "./i18n";
import { Icon, type IconName } from "./Icon";
import { diff } from "./text";

const SEVERITY: Record<Finding["severity"], IconName> = { error: "cross", warning: "warn", info: "dash" };

export function Issues({ items, tr, busy, onShow, onFix }: {
  items: Finding[]; tr: Translator; busy: boolean; onShow(f: Finding): void; onFix(f: Finding): void;
}) {
  if (!items.length) return <p className="empty">{tr.t("noIssues")}</p>;
  return (
    <ul className="rows">
      {items.map((f) => (
        <li key={`${f.rule}-${f.start}-${f.end}`} className={f.severity}>
          <button className="row" onClick={() => onShow(f)}>
            <span className="sign" role="img" aria-label={tr.t(f.severity)} title={tr.t(f.severity)}>
              <Icon name={SEVERITY[f.severity]} size={16} />
            </span>
            <span className="grow">{tr.rule(f)}</span>
            <code>{f.rule}</code>
          </button>
          {f.fix !== null && <button disabled={busy} onClick={() => onFix(f)}>{tr.t("fix")}</button>}
        </li>
      ))}
    </ul>
  );
}

const STATUS: Record<Item["status"], IconName> = { pass: "check", attention: "warn", not_judged: "dash" };

export function Checklist({ load, stamp, tr }: { load(): Promise<Item[]>; stamp: string; tr: Translator }) {
  const [items, setItems] = useState<Item[]>([]);
  useEffect(() => {
    let live = true;
    load().then((rows) => live && setItems(rows), () => undefined);
    return () => { live = false; };
    // `stamp` changes with every saved version.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [stamp]);
  return (
    <ul className="rows checklist">
      {items.map((item) => (
        <li key={item.id} className={item.status}>
          <div className="row">
            <span className="sign"><Icon name={STATUS[item.status]} size={16} /></span>
            <span className="grow">{tr.item(item)}</span>
            <span className="status">
              {item.data.whole !== undefined && item.status !== "not_judged" && `${item.data.part} / ${item.data.whole} · `}
              {item.id === "chapters" && `${item.data.count} · `}
              {tr.t(item.status)}
            </span>
          </div>
        </li>
      ))}
    </ul>
  );
}

function LineDiff({ before, after, tr }: { before: string; after: string; tr: Translator }) {
  const edits = diff(before.split("\n"), after.split("\n"));
  if (edits.every((e) => e.type === "same")) return <p className="quiet">{tr.t("noChange")}</p>;
  const blocks: { type: string; lines: string[] }[] = [];
  for (const { type, value } of edits) {
    const last = blocks.at(-1);
    if (last?.type === type) last.lines.push(value);
    else blocks.push({ type, lines: [value] });
  }
  return (
    <div className="linediff">
      {blocks.map((block, i) =>
        block.type === "same" ? (
          <p key={i} className="skipped">{tr.t("unchangedLines", { n: block.lines.length })}</p>
        ) : block.type === "removed" ? (
          <p key={i} className="passage del"><del>{block.lines.join("\n")}</del></p>
        ) : (
          <p key={i} className="passage ins"><ins>{block.lines.join("\n")}</ins></p>
        ),
      )}
    </div>
  );
}

export function Versions({ client, path, version, content, tr, busy, onRestore }: {
  client: ProjectApi; path: string; version: number; content: string; tr: Translator; busy: boolean; onRestore(n: number): void;
}) {
  const [items, setItems] = useState<Version[]>([]);
  const [open, setOpen] = useState<{ n: number; content: string } | null>(null);
  useEffect(() => {
    let live = true;
    setOpen(null);
    client.versions(path).then((rows) => live && setItems(rows), () => undefined);
    return () => { live = false; };
  }, [client, path, version]);
  const show = async (n: number) =>
    setOpen(open?.n === n ? null : { n, content: (await client.version(path, n)).content });
  const time = new Intl.DateTimeFormat(tr.lang === "zh" ? "zh-CN" : "en-GB", { dateStyle: "medium", timeStyle: "short" });
  return (
    <ul className="rows versions">
      {items.map((v) => (
        <li key={v.version}>
          <button className="row" aria-expanded={open?.n === v.version} disabled={v.version === version} onClick={() => show(v.version)}>
            <b className="number">{v.version}</b>
            <span className="grow">{tr.reason(v.reason)}<time>{time.format(new Date(v.created_at))}</time></span>
            {v.version === version && <span className="status">{tr.t("current")}</span>}
          </button>
          {open?.n === v.version && (
            <div className="version-body">
              <LineDiff before={content} after={open.content} tr={tr} />
              <button className="primary" disabled={busy} onClick={() => onRestore(v.version)}>{tr.t("restore")}</button>
            </div>
          )}
        </li>
      ))}
    </ul>
  );
}
