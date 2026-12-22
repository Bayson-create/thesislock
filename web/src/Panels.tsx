import { useEffect, useState } from "react";
import { ApiError, type FileInfo, type Finding, type Item, type ProjectApi, type Version } from "./api";
import type { Translator } from "./i18n";
import { Icon, type IconName } from "./Icon";
import { Passage } from "./LockView";
import { diff, marked, offsets } from "./text";

const SEVERITY: Record<Finding["severity"], IconName> = { error: "stop", warning: "warn", info: "hint" };

/** What a fix changes, without the neighbouring letter that the filler rule takes along. */
function preview(f: Finding, content: string, at: ReturnType<typeof offsets>): [string, string] {
  const old = content.slice(at.toUnits(f.start), at.toUnits(f.end));
  const extra = f.rule === "STY002" ? Math.max(0, old.length - String(f.data.text).length) : 0;
  return [old.slice(0, old.length - extra), f.fix!.slice(0, f.fix!.length - extra)];
}

interface IssuesProps {
  items: Finding[]; files: FileInfo[]; content: string; active: Finding | null; tr: Translator; busy: boolean;
  onShow(f: Finding): void; onFix(f: Finding): void; onFile(path: string): void;
}

export function Issues({ items, files, content, active, tr, busy, onShow, onFix, onFile }: IssuesProps) {
  const { t } = tr;
  const at = offsets(content);
  const others = files.filter((f) => f.issues > 0);
  return (
    <>
      {!items.length && <p className="empty">{t("noIssues")}</p>}
      <ul className="rows issues" hidden={!items.length}>
        {items.map((f) => {
          const [old, fixed] = f.fix === null ? [] : preview(f, content, at);
          return (
          <li key={`${f.rule}-${f.start}-${f.end}`} id={`issue-${f.rule}-${f.start}`} className={f.severity}>
            <button className="row" aria-current={f === active || undefined} onClick={() => onShow(f)}>
              <span className="sign" role="img" aria-label={t(f.severity)} title={t(f.severity)}>
                <Icon name={SEVERITY[f.severity]} size={16} />
              </span>
              <span className="grow">
                {tr.rule(f)}
                {f.fix !== null && (
                  <span className={`preview${/^[^\p{L}\p{N}]{1,2}$/u.test(old!) ? " tiny" : ""}`}>
                    {fixed ? <><del>{old}</del>{" → "}<ins>{fixed}</ins></> : <>{t("removes")} <del>{old}</del></>}
                  </span>
                )}
              </span>
              <code>{f.rule}</code>
            </button>
            {f.fix !== null && <button disabled={busy} onClick={() => onFix(f)}>{t("fix")}</button>}
          </li>
          );
        })}
      </ul>
      {others.length > 0 && (
        <section className="elsewhere">
          <h3>{t("otherFiles")}</h3>
          <ul className="rows">
            {others.map((f) => (
              <li key={f.path}>
                <button className="row" disabled={busy} onClick={() => onFile(f.path)}>
                  <span className="grow">{f.path}</span>
                  <span className="status">{[t("issueCount", { n: f.issues }), f.fixes > 0 && t("fixCount", { n: f.fixes })].filter(Boolean).join(" · ")}</span>
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}
    </>
  );
}

/** Rows from the server, or why there are none yet. */
function useRows<T>(load: () => Promise<T[]>, stamp: string) {
  const [rows, setRows] = useState<T[] | null>(null);
  const [failed, setFailed] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let live = true;
    setFailed(null);
    load().then((next) => live && setRows(next), (e: unknown) => live && setFailed(e instanceof ApiError ? e.code : "unknown"));
    return () => { live = false; };
    // `stamp` changes with every saved version.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [stamp, attempt]);
  return { rows, failed, retry: () => setAttempt(attempt + 1) };
}

function Waiting({ failed, retry, tr }: { failed: string | null; retry(): void; tr: Translator }) {
  if (failed === null) return <p className="empty" role="status">{tr.t("loading")}</p>;
  return (
    <div className="empty" role="alert">
      <p>{tr.failure(failed)}</p>
      <button onClick={retry}>{tr.t("retry")}</button>
    </div>
  );
}

const STATUS: Record<Item["status"], IconName> = { pass: "check", attention: "warn", not_judged: "dash" };

export function Checklist({ load, stamp, tr, busy, onFollow }: {
  load(): Promise<Item[]>; stamp: string; tr: Translator; busy: boolean; onFollow(item: Item): void;
}) {
  const { rows, failed, retry } = useRows(load, stamp);
  if (failed !== null || !rows) return <Waiting failed={failed} retry={retry} tr={tr} />;
  const items = (["attention", "pass", "not_judged"] as const).flatMap((status) => rows.filter((item) => item.status === status));
  return (
    <ul className="rows checklist">
      {items.map((item) => {
        const body = (
          <>
            <span className="sign"><Icon name={STATUS[item.status]} size={16} /></span>
            <span className="grow">
              {tr.item(item)}
              {item.data.missing && <span className="preview">{tr.missing(String(item.data.missing))}</span>}
              {item.data.path && <span className="preview">{item.data.path}</span>}
            </span>
            <span className="status">
              {item.data.whole !== undefined && item.status !== "not_judged" && `${item.data.part} / ${item.data.whole} · `}
              {item.id === "chapters" && `${item.data.count} · `}
              {tr.t(item.status)}
            </span>
            {item.data.path && <Icon name="next" size={16} />}
          </>
        );
        return (
          <li key={item.id} className={item.status}>
            {item.data.path ? <button className="row" disabled={busy} onClick={() => onFollow(item)}>{body}</button> : <div className="row">{body}</div>}
          </li>
        );
      })}
    </ul>
  );
}

/** A rewritten line shows the words that differ, like a rewrite does. */
function Changed({ before, after, names }: { before: string; after: string; names: [string, string] }) {
  const [left, right] = marked(before, after, [], []);
  return <div><b className="which">{names[0]}</b><Passage parts={left} side="del" /><b className="which">{names[1]}</b><Passage parts={right} side="ins" /></div>;
}

function LineDiff({ before, after, names: [now, then], tr }: { before: string; after: string; names: [string, string]; tr: Translator }) {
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
        ) : block.type === "removed" && blocks[i + 1]?.type === "added" ? (
          <Changed key={i} before={block.lines.join("\n")} after={blocks[i + 1]!.lines.join("\n")} names={[now, then]} />
        ) : block.type === "added" && blocks[i - 1]?.type === "removed" ? null : block.type === "removed" ? (
          <div key={i}><b className="which">{now}</b><p className="passage del"><del>{block.lines.join("\n")}</del></p></div>
        ) : (
          <div key={i}><b className="which">{then}</b><p className="passage ins"><ins>{block.lines.join("\n")}</ins></p></div>
        ),
      )}
    </div>
  );
}

export function Versions({ client, path, version, content, tr, busy, onRestore }: {
  client: ProjectApi; path: string; version: number; content: string; tr: Translator; busy: boolean; onRestore(n: number): void;
}) {
  const { rows: items, failed, retry } = useRows<Version>(() => client.versions(path), `${client.id}${path}${version}`);
  const [open, setOpen] = useState<{ n: number; content: string } | null>(null);
  useEffect(() => setOpen(null), [client, path, version]);
  if (failed !== null || !items) return <Waiting failed={failed} retry={retry} tr={tr} />;
  const show = async (n: number) =>
    setOpen(open?.n === n ? null : { n, content: (await client.version(path, n)).content });
  const time = new Intl.DateTimeFormat(tr.lang === "zh" ? "zh-CN" : "en-GB", { dateStyle: "medium", timeStyle: "short" });
  return (
    <ul className="rows versions">
      {items.map((v) => (
        <li key={v.version}>
          <button className="row" aria-expanded={open?.n === v.version} disabled={v.version === version} onClick={() => show(v.version)}>
            <b className="number">{v.version}</b>
            <span className="grow">{tr.reason(v.reason)}{v.excerpt && <span className="preview">{v.excerpt}</span>}<time>{time.format(new Date(v.created_at))}</time></span>
            {v.version === version && <span className="status">{tr.t("current")}</span>}
            {v.version !== version && <Icon name="next" size={16} />}
          </button>
          {open?.n === v.version && (
            <div className="version-body">
              <button className="primary" disabled={busy} onClick={() => onRestore(v.version)}>{tr.t("restore")}</button>
              <LineDiff before={content} after={open.content} names={[`${tr.t("current")} · ${version}`, tr.t("version", { n: v.version })]} tr={tr} />
            </div>
          )}
        </li>
      ))}
    </ul>
  );
}
