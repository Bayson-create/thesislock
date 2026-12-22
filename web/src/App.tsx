import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, ApiError, type FileInfo, type FileRow, type Finding, type Item, type State, type Suggestion } from "./api";
import { Editor, type EditorHandle, type Range } from "./Editor";
import { translator, type Key, type Lang } from "./i18n";
import { Icon, type IconName } from "./Icon";
import { Checklist, Issues, Versions } from "./Panels";
import { VerdictChip } from "./LockView";
import { Closed, Composer, RewriteList, type Draft } from "./Rewrites";
import { offsets, proseAt } from "./text";

type Tab = "rewrites" | "issues" | "versions" | "checklist";
type Pane = "files" | "text" | "review";
interface Toast { text: string; bad?: boolean; undo?: () => void; conflict?: number; show?: () => void }

const VERDICT_SIGN: Record<Suggestion["lock"]["verdict"], IconName> = { kept: "lock", confirm: "eye", blocked: "broken" };
const ISSUE_SIGN: Record<Finding["severity"], IconName> = { error: "stop", warning: "warn", info: "hint" };
/** The rule behind an open checklist item, so that the way there ends at the very place. */
const ITEM_RULE: Record<string, string> = { sources_listed: "CIT003", doi: "CIT006" };
const DRAFTS = "thesislock-drafts";
function storedDrafts(): Map<string, Draft> {
  try {
    return new Map(JSON.parse(localStorage.getItem(DRAFTS) ?? "[]") as [string, Draft][]);
  } catch {
    return new Map();
  }
}
const TABS: Tab[] = ["rewrites", "issues", "versions", "checklist"];
const PANES: [Pane, IconName][] = [["files", "files"], ["text", "text"], ["review", "review"]];

function remembered<T extends string>(key: string, allowed: readonly T[], fallback: T): T {
  const value = localStorage.getItem(key) as T | null;
  return value && allowed.includes(value) ? value : fallback;
}

/** The address keeps the place, so a reload or a bookmark returns to it. */
const place = () => new URLSearchParams(location.hash.slice(1));
const placed = <T extends string>(key: string, allowed: readonly T[], fallback: T): T => {
  const value = place().get(key) as T | null;
  return value && allowed.includes(value) ? value : fallback;
};

export function App() {
  const [lang, setLang] = useState<Lang>(() =>
    remembered("thesislock-lang", ["en", "zh"], navigator.language.startsWith("zh") ? "zh" : "en"));
  const [theme, setTheme] = useState(() =>
    remembered("thesislock-theme", ["light", "dark"], matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light"));
  const tr = useMemo(() => translator(lang), [lang]);
  const { t } = tr;

  const [state, setState] = useState<State | null>(null);
  const [projectId, setProjectId] = useState("");
  const [files, setFiles] = useState<FileInfo[]>([]);
  const [file, setFile] = useState<FileRow | null>(null);
  const [findings, setFindings] = useState<Finding[]>([]);
  const [locks, setLocks] = useState<[number, number][]>([]);
  const [suggestions, setSuggestions] = useState<Suggestion[]>([]);
  const [active, setActive] = useState<string | null>(null);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [tab, setTab] = useState<Tab>(() => placed("tab", TABS, "rewrites"));
  const [pane, setPane] = useState<Pane>(() => placed("pane", PANES.map(([name]) => name), "text"));
  const [dirty, setDirty] = useState(false);
  const [busy, setBusy] = useState(false);
  /** Which slow action is running, to be named on its own button. */
  const [doing, setDoing] = useState("");
  const [closed, setClosed] = useState<Suggestion[]>([]);
  /** The author tapped a marked passage; phones then show what it is below the text. */
  const [pointed, setPointed] = useState(false);
  const [failed, setFailed] = useState("");
  const [toast, setToast] = useState<Toast | null>(null);
  const [issue, setIssue] = useState<Finding | null>(null);
  const [removing, setRemoving] = useState(false);
  const editor = useRef<EditorHandle>(null);
  const upload = useRef<HTMLInputElement>(null);
  const dialog = useRef<HTMLDialogElement>(null);
  const current = useRef("");
  const saveAgain = useRef(false);
  /** Unfinished rewrites, one per file, so that looking elsewhere does not lose them. */
  const drafts = useRef(storedDrafts());

  const client = useMemo(() => api.project(projectId), [projectId]);
  const write = (next: Draft | null) => {
    if (next) drafts.current.set(current.current, next);
    else drafts.current.delete(current.current);
    localStorage.setItem(DRAFTS, JSON.stringify([...drafts.current]));
    setDraft(next);
  };

  useEffect(() => {
    document.documentElement.lang = lang === "zh" ? "zh-CN" : "en";
    document.documentElement.dataset.theme = theme;
  }, [lang, theme]);

  useEffect(() => {
    if (file) history.replaceState(null, "", `#${new URLSearchParams({ thesis: projectId, file: file.path, tab, pane })}`);
  }, [projectId, file, tab, pane]);

  useEffect(() => {
    if (!toast || toast.bad || toast.conflict) return;
    const timer = setTimeout(() => setToast(null), 7000);
    return () => clearTimeout(timer);
  }, [toast]);

  useEffect(() => {
    if (!dirty) return;
    const warn = (event: BeforeUnloadEvent) => event.preventDefault();
    addEventListener("beforeunload", warn);
    return () => removeEventListener("beforeunload", warn);
  }, [dirty]);

  useEffect(() => {
    if (removing) dialog.current?.showModal();
    else dialog.current?.close();
  }, [removing]);

  const report = useCallback((error: unknown) => {
    const failure = error instanceof ApiError ? error : new ApiError("unknown", 0);
    setToast({
      text: tr.failure(failure.code, failure.data.path),
      bad: true,
      ...(failure.code === "version_conflict" && { conflict: Number(failure.data.version) }),
    });
  }, [tr]);

  /** One user action at a time. Any failure becomes a message. */
  const act = async (work: () => Promise<void>, name = "") => {
    if (busy) return;
    setBusy(true);
    setDoing(name);
    setToast(null);
    try {
      await work();
    } catch (error) {
      report(error);
    } finally {
      setBusy(false);
      setDoing("");
    }
  };

  const load = (id: string, path: string) => {
    const project = api.project(id);
    return Promise.all([project.overview(), project.findings(path), project.suggestions(path), project.closed(path)]);
  };
  const apply = ([overview, check, open, handled]: Awaited<ReturnType<typeof load>>) => {
    setFiles(overview.files);
    setFindings(check.findings);
    setIssue(null);
    setLocks(check.locks);
    setSuggestions(open);
    setClosed(handled);
    setPointed(false);
    setActive((id_) => (open.some((s) => s.id === id_) ? id_ : ((open.find((s) => s.lock.verdict === "blocked") ?? open[0])?.id ?? null)));
  };

  const refresh = async (id: string, path: string) => {
    const loaded = await load(id, path);
    if (current.current === `${id}/${path}`) apply(loaded);
    return loaded[2];
  };

  /** The text and what was found in it appear together, never "no issues" first. */
  const openFile = async (id: string, path: string) => {
    const [row, loaded] = await Promise.all([api.project(id).file(path), load(id, path)]);
    current.current = `${id}/${path}`;
    setFile(row);
    setDirty(false);
    setDraft(drafts.current.get(current.current) ?? null);
    apply(loaded);
  };

  const openProject = async (id: string) => {
    const overview = await api.project(id).overview();
    setProjectId(id);
    setFiles(overview.files);
    const first =
      overview.files.find((f) => f.path === place().get("file")) ??
      [...overview.files].sort((a, b) => b.suggestions - a.suggestions)[0];
    if (first) await openFile(id, first.path);
  };

  const loadState = async (prefer?: string) => {
    const next = await api.state();
    setState(next);
    const id = prefer ?? (next.projects.find((p) => p.id === place().get("thesis")) ?? next.projects[0])?.id;
    if (id) await openProject(id);
    else {
      setProjectId("");
      setFiles([]);
      setFile(null);
    }
  };
  const start = () => {
    setFailed("");
    loadState().catch((error: unknown) => setFailed(error instanceof ApiError ? error.code : "unknown"));
  };
  useEffect(() => {
    start();
    // Only once.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  /** The server returned a new version of the open file. */
  const adopt = async (row: FileRow) => {
    editor.current?.replace(row.content);
    setFile(row);
    setDirty(false);
    await refresh(projectId, row.path);
  };

  /** Everything the server does refers to saved text, so unsaved edits go first. */
  const saved = async (): Promise<FileRow> => {
    const text = editor.current?.text() ?? file!.content;
    if (text === file!.content) return file!;
    const row = await client.save(file!.path, text, file!.version);
    setFile(row);
    // The author may have typed on while the request was running.
    setDirty((editor.current?.text() ?? text) !== text);
    return row;
  };
  const frozen = async (work: () => Promise<void>) => {
    const target = editor.current;
    target?.freeze(true);
    try {
      await work();
    } finally {
      target?.freeze(false);
    }
  };
  /** The newest saved state of a file that `row` once described, with the open edits saved on top. */
  const latest = async (row: FileRow): Promise<FileRow> => {
    const now = await client.file(row.path);
    const text = editor.current?.text() ?? now.content;
    return text === now.content ? now : client.save(row.path, text, now.version);
  };
  const showHandled = () => {
    setPane("review");
    setTab("rewrites");
    setToast(null);
    requestAnimationFrame(() => {
      const list = document.querySelector<HTMLDetailsElement>(".closed");
      if (!list) return;
      list.open = true;
      list.scrollIntoView({ block: "start" });
    });
  };
  const save = () => {
    // Saving while something else runs is remembered, never dropped.
    if (busy) saveAgain.current = true;
    else void act(async () => {
      const left = await refresh(projectId, (await saved()).path);
      if (left.length < suggestions.length) setToast({ text: t("setAside"), show: showHandled });
    });
  };
  useEffect(() => {
    if (busy || !saveAgain.current) return;
    saveAgain.current = false;
    save();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [busy]);

  /** Apply a server-side change and offer to take it back. */
  const change = (text: string, work: (row: FileRow) => Promise<FileRow>, undone?: () => Promise<void>) =>
    act(() => frozen(async () => {
      const before = await saved();
      const row = await work(before);
      await adopt(row);
      setToast({
        text,
        undo: () => act(() => frozen(async () => {
          // Restoring the older version also drops later edits, so those are saved as a version of their own first.
          const back = await client.restore(row.path, before.version, (await latest(row)).version);
          await undone?.();
          await adopt(back);
        })),
      });
    }));

  const fix = (f: Finding) => change(t("fixed"), (row) => client.fix(row.path, f.rule, f.start, row.version));

  /** From an open checklist item to the file that keeps it open. */
  const follow = (item: Item) =>
    act(async () => {
      await saved();
      const path = String(item.data.path);
      await openFile(projectId, path);
      if (item.id === "vector_figures") return setPane("text");
      setTab("issues");
      const found = (await client.findings(path)).findings.findIndex((f) => f.rule === ITEM_RULE[item.id]);
      setFindings((all) => {
        if (all[found]) setTimeout(() => showIssue(all[found]!));
        return all;
      });
    });

  const switchFile = (path: string) => {
    if (path === file?.path) return setPane("text");
    void act(async () => {
      if (file) await saved();
      await openFile(projectId, path);
      setPane("text");
    });
  };

  const settle = async (keep: boolean) => {
    const version = toast?.conflict;
    await act(() => frozen(async () => {
      if (keep && version) await adopt(await client.save(file!.path, editor.current!.text(), version));
      else await adopt(await client.file(file!.path));
    }));
  };

  const compose = () => {
    if (draft?.replacement.trim()) {
      setTab("rewrites");
      return setPane("review");
    }
    const text = editor.current!.text();
    let [from, to] = editor.current!.selection();
    while (from < to && /\s/.test(text[from]!)) from++;
    while (to > from && /\s/.test(text[to - 1]!)) to--;
    if (from === to) {
      const [top, bottom] = editor.current!.visible();
      if (from < top || from > bottom) from = top;
    }
    const range = from < to ? [from, to] as const : proseAt(text, from);
    if (!range) return setToast({ text: t("e_bad_selection"), bad: true });
    void act(async () => {
      if (dirty) await refresh(projectId, (await saved()).path);
      write({ from: range[0], to: range[1], original: text.slice(...range), replacement: "" });
      setTab("rewrites");
      setPane("review");
    });
  };

  const submit = (send: (start: number, end: number, version: number) => Promise<Suggestion>, name = "") =>
    act(async () => {
      if (!draft) return;
      const row = await saved();
      let { from } = draft;
      if (row.content.slice(from, draft.to) !== draft.original) {
        from = row.content.indexOf(draft.original);
        if (from < 0) throw new ApiError("anchor_missing", 409);
        if (row.content.indexOf(draft.original, from + 1) >= 0) throw new ApiError("anchor_ambiguous", 409);
      }
      const at = offsets(row.content);
      const added = await send(at.toPoints(from), at.toPoints(from + draft.original.length), row.version);
      write(null);
      await refresh(projectId, row.path);
      setActive(added.id);
    }, name);
  const discard = () => {
    const left = draft;
    write(null);
    if (left?.replacement.trim()) setToast({ text: t("discarded"), undo: () => { setToast(null); write(left); } });
  };

  const importZip = (zip: File) =>
    act(async () => {
      if (file) await saved();
      const project = await api.importZip(zip.name.replace(/\.zip$/i, ""), zip);
      await loadState(project.id);
      setToast({ text: t("imported", { name: project.name }) });
    }, "import");

  const points = useMemo(() => offsets(file?.content ?? ""), [file?.content]);
  const marks = useMemo<Range[]>(() => {
    // The filler fix also rewrites the next letter, which is not part of what the reader should look at.
    const visible = (f: Finding) => (f.rule === "STY002" ? f.start + String(f.data.text).length : f.end);
    const range = (start: number, end: number, className: string, sign?: IconName) =>
      ({ from: points.toUnits(start), to: points.toUnits(end), className, ...(sign && { sign }) });
    return [
      ...locks.map(([start, end]) => range(start, end, "m-fact")),
      ...(tab === "issues" ? findings.map((f) => range(f.start, visible(f), `m-issue ${f.severity}${f === issue ? " active" : ""}`, ISSUE_SIGN[f.severity])) : []),
      ...(tab === "rewrites" && !draft
        ? suggestions.map((s) => range(s.start, s.end, `m-rewrite ${s.lock.verdict}${s.id === active ? " active" : ""}`, VERDICT_SIGN[s.lock.verdict]))
        : []),
      ...(draft ? [{ from: draft.from, to: draft.to, className: "m-rewrite drafting" }] : []),
    ];
  }, [locks, findings, suggestions, active, issue, tab, draft, points]);

  const show = (start: number, end: number) => editor.current?.reveal(points.toUnits(start), points.toUnits(end));
  const openRewrite = (item: Suggestion) => {
    setActive(item.id === active ? null : item.id);
    show(item.start, item.end);
  };
  const showIssue = (f: Finding) => {
    setIssue(f);
    show(f.start, f.end);
  };
  /** Selects what the marked passage belongs to. Only its sign leaves the text, so the words stay easy to edit. */
  const point = (position: number, sign: boolean) => {
    const inside = <T extends { start: number; end: number }>(list: T[]) =>
      list.find((x) => points.toUnits(x.start) <= position && position <= points.toUnits(x.end));
    let row = "";
    if (tab === "issues") {
      const hit = inside(findings);
      if (!hit) return;
      setIssue(hit);
      row = `issue-${hit.rule}-${hit.start}`;
    } else if (tab === "rewrites" && !draft) {
      const hit = inside(suggestions);
      setPointed(hit !== undefined);
      if (!hit) return;
      setActive(hit.id);
      row = `rewrite-${hit.id}`;
    } else return;
    if (sign) setPane("review");
    requestAnimationFrame(() => document.getElementById(row)?.scrollIntoView({ block: "nearest" }));
  };
  const target = pointed && tab === "rewrites" && !draft ? suggestions.find((s) => s.id === active) : undefined;

  const pick = <T extends string>(key: string, value: T, set: (value: T) => void) => {
    localStorage.setItem(key, value);
    set(value);
  };
  const project = state?.projects.find((p) => p.id === projectId);
  const count: Partial<Record<Tab, number>> = { rewrites: suggestions.length, issues: findings.length };

  return (
    <div className="app" data-pane={pane}>
      <header className="top">
        <h1><Icon name="lock" size={20} />ThesisLock</h1>
        {state?.demo && <span className="tag">{t("demo")}</span>}
        <span className="grow" />
        <button className="quiet-button" lang={lang === "en" ? "zh-CN" : "en"}
          onClick={() => pick("thesislock-lang", lang === "en" ? "zh" : "en", setLang)}>{t("language")}</button>
        <button className="round" aria-label={t(theme === "dark" ? "toLight" : "toDark")}
          onClick={() => pick("thesislock-theme", theme === "dark" ? "light" : "dark", setTheme)}>
          <Icon name={theme === "dark" ? "sun" : "moon"} />
        </button>
      </header>

      <nav className="files" aria-label={t("files")}>
        {state && state.projects.length > 0 && (
          <select aria-label={t("project")} value={projectId} disabled={busy}
            onChange={(e) => {
              // Read now: React sets the list back to the old thesis before the save is done.
              const id = e.target.value;
              void act(async () => { if (file) await saved(); await openProject(id); });
            }}>
            {state.projects.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select>
        )}
        <ul>
          {files.map((f) => (
            <li key={f.path}>
              <button aria-current={f.path === file?.path || undefined} disabled={busy} onClick={() => switchFile(f.path)}>
                <span className="grow name" title={f.path}>{f.path}</span>
                {f.blocked > 0 && <span className="count bad" aria-label={`${t("blocked")} ${f.blocked}`} title={t("blocked")}><Icon name="broken" size={14} />{f.blocked}</span>}
                {f.suggestions > f.blocked && <span className="count" aria-label={`${t("rewrites")} ${f.suggestions - f.blocked}`} title={t("rewrites")}><Icon name="pen" size={14} />{f.suggestions - f.blocked}</span>}
              </button>
            </li>
          ))}
        </ul>
        <div className="file-actions">
          <input ref={upload} type="file" accept=".zip,application/zip" hidden aria-label={t("importZip")}
            onChange={(e) => { const zip = e.target.files?.[0]; e.target.value = ""; if (zip) void importZip(zip); }} />
          <button disabled={busy} onClick={() => upload.current?.click()}><Icon name="up" />{t(doing === "import" ? "working" : "importZip")}</button>
          {project && (
            <>
              <button disabled={busy} onClick={() => act(async () => {
                if (file) await refresh(projectId, (await saved()).path);
                await client.exportZip();
                setToast({ text: t("exported") });
              }, "export")}><Icon name="down" />{t(doing === "export" ? "working" : "exportZip")}</button>
              <button className="quiet-button" disabled={busy} onClick={() => setRemoving(true)}><Icon name="trash" />{t("remove")}</button>
            </>
          )}
        </div>
      </nav>

      <main className="sheet">
        {file ? (
          <>
            <div className={`bar ${dirty ? "dirty" : ""}`}>
              <h2>{file.path}</h2>
              <span className={`savestate ${dirty ? "dirty" : ""}`} role="status">
                {dirty ? t("unsaved") : t("version", { n: file.version })}
              </span>
              <span className="grow" />
              {dirty && <button disabled={busy} onClick={save}>{t("save")}</button>}
              {!file.path.endsWith(".bib") && (
                <button className="rewrite" disabled={busy} onMouseDown={(e) => e.preventDefault()} onClick={compose}><Icon name="pen" />{t("rewrite")}</button>
              )}
            </div>
            <Editor key={`${projectId}/${file.path}`} ref={editor} path={file.path} base={file.content}
              label={t("editor", { path: file.path })} ranges={marks}
              onChange={(text) => setDirty(text !== file.content)} onSave={save} onPoint={point} />
            {target && (
              <div className="pointed">
                <span className="grow"><VerdictChip verdict={target.lock.verdict} tr={tr} /></span>
                <button onClick={() => setPane("review")}>{t("review")}</button>
              </div>
            )}
            {issue && tab === "issues" && (
              <div className="pointed">
                <span className={issue.severity}><span className="sign"><Icon name={ISSUE_SIGN[issue.severity]} /></span></span>
                <span className="grow">{tr.rule(issue)}</span>
                {issue.fix !== null && <button disabled={busy} onClick={() => fix(issue)}>{t("fix")}</button>}
                <button onClick={() => setPane("review")}>{t("review")}</button>
              </div>
            )}
          </>
        ) : (
          <div className="blank">
            <p role="status">{failed ? tr.failure(failed) : t(state ? "noProject" : "loading")}</p>
            {failed && <button className="primary" onClick={start}>{t("retry")}</button>}
            {state && <button className="primary" disabled={busy} onClick={() => upload.current?.click()}><Icon name="up" />{t("importZip")}</button>}
          </div>
        )}
      </main>

      <aside className="review" aria-label={t("review")}>
        {file && (
          <>
            <button className="where" onClick={() => setPane("files")}>{file.path}<Icon name="next" size={14} /></button>
            <div className="tabs" role="tablist" aria-label={t("review")}>
              {TABS.map((name) => (
                <button key={name} role="tab" id={`tab-${name}`} aria-selected={tab === name} aria-controls="panel"
                  tabIndex={tab === name ? 0 : -1} onClick={() => setTab(name)}
                  onKeyDown={(e) => {
                    const step = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
                    if (!step) return;
                    const next = TABS[(TABS.indexOf(name) + step + TABS.length) % TABS.length]!;
                    setTab(next);
                    document.getElementById(`tab-${next}`)?.focus();
                  }}>
                  {t(name)}{count[name] ? <span className="n">{count[name]}</span> : null}
                </button>
              ))}
            </div>
            <div className="panel" id="panel" role="tabpanel" aria-labelledby={`tab-${tab}`} tabIndex={0}>
              {tab === "rewrites" && (
                <>
                  {draft && (
                    <Composer key={draft.from} draft={draft} model={state?.model ?? null} tr={tr} busy={busy} onClose={discard} onText={(replacement) => write({ ...draft, replacement })}
                      onAdd={(text) => submit((s, e, v) => client.propose(file.path, s, e, text, v, draft.parent))}
                      onAsk={(wish) => submit((s, e, v) => client.edit(file.path, s, e, wish, v), "ask")} working={doing === "ask"} />
                  )}
                  {!draft && state?.model && !file.path.endsWith(".bib") && (
                    <button className="wide" disabled={busy} onClick={() => act(async () => {
                      const result = await client.review((await saved()).path);
                      await refresh(projectId, file.path);
                      setToast({ text: t("reviewDone", result) });
                    }, "review")}>{doing === "review" ? t("working") : t("reviewModel", { model: state.model })}</button>
                  )}
                  {!draft && !suggestions.length && <p className="empty">{t("noRewrites")}</p>}
                  {!draft && (
                    <RewriteList items={suggestions} active={active} tr={tr} busy={busy} onOpen={openRewrite}
                      onAccept={(s) => change(t("accepted"), () => client.accept(s.id, s.lock.verdict === "confirm"), () => client.reopen(s.id))}
                      onDismiss={(s) => act(async () => { await client.dismiss(s.id); await refresh(projectId, file.path); setToast({ text: t("dismissed"), undo: () => act(async () => { await client.reopen(s.id); await refresh(projectId, file.path); setActive(s.id); }) }); })}
                      onLocate={(s) => { show(s.start, s.end); setPane("text"); }}
                      onPutBack={(s, text) => act(async () => {
                        const row = await saved();
                        const at = offsets(row.content);
                        const start = at.toUnits(s.start);
                        if (row.content.slice(start, start + s.original.length) !== s.original) throw new ApiError("anchor_missing", 409);
                        const fixed = await client.propose(file.path, s.start, s.end, text, row.version, s.id);
                        await refresh(projectId, file.path);
                        setActive(fixed.id);
                      })}
                      onRepair={(s) => write({ from: points.toUnits(s.start), to: points.toUnits(s.end), original: s.original, replacement: s.replacement, repair: true, parent: s.id })} />
                  )}
                  {!draft && <Closed items={closed} tr={tr} busy={busy} onTakeBack={(s) => act(() => frozen(async () => {
                    await saved();
                    await adopt(await client.withdraw(s.id));
                    setActive(s.id);
                    setToast({ text: t("takenBack") });
                  }))} />}
                </>
              )}
              {tab === "issues" && (
                <>
                  {file.path.endsWith(".bib") && findings.some((f) => f.rule === "CIT006") && (
                    <button className="wide" disabled={busy} onClick={() => act(async () => {
                      const result = await client.doi();
                      await refresh(projectId, file.path);
                      if (result.added) setTab("rewrites");
                      if (result.failed && !result.added) throw new ApiError("offline", 0);
                      setToast({ text: t(result.failed ? "doiPartial" : "doiDone", result) });
                    }, "doi")}>{t(doing === "doi" ? "working" : "findDois")}</button>
                  )}
                  <Issues items={findings} files={files.filter((f) => f.path !== file.path)} content={file.content} active={issue} tr={tr} busy={busy}
                    onFile={(path) => act(async () => { await saved(); await openFile(projectId, path); })}
                    onShow={(f) => { showIssue(f); setPane("text"); }}
                    onFix={fix} />
                </>
              )}
              {tab === "versions" && (
                <Versions client={client} path={file.path} version={file.version} content={file.content} tr={tr} busy={busy}
                  onRestore={(n) => change(t("restored", { n }), (row) => client.restore(row.path, n, row.version))} />
              )}
              {tab === "checklist" && (
                <Checklist load={client.checklist} stamp={`${projectId}${file.path}${file.version}`} tr={tr} busy={busy} onFollow={follow} />
              )}
            </div>
          </>
        )}
      </aside>

      <nav className="dock" aria-label={t("text")}>
        {PANES.map(([name, icon]) => (
          <button key={name} aria-current={pane === name || undefined} onClick={() => setPane(name)}>
            <Icon name={icon} />{t(name as Key)}
            {name === "review" && suggestions.length > 0 && <span className="n">{suggestions.length}</span>}
          </button>
        ))}
      </nav>

      <div className="toast-area" role="status">
        {toast && (
          <div className={`toast ${toast.bad ? "bad" : ""}`}>
            <Icon name={toast.bad ? "warn" : "check"} />
            <span className="grow">{toast.text}</span>
            {toast.show && <button onClick={toast.show}>{t("review")}</button>}
            {toast.undo && <button onClick={toast.undo}>{t("undo")}</button>}
            {toast.conflict && (
              <>
                <button onClick={() => settle(true)}>{t("keepMine")}</button>
                <button onClick={() => settle(false)}>{t("loadLatest")}</button>
              </>
            )}
            <button className="round" aria-label={t("close")} onClick={() => setToast(null)}><Icon name="cross" /></button>
          </div>
        )}
      </div>

      <dialog ref={dialog} onClose={() => setRemoving(false)} aria-labelledby="remove-title">
        <p id="remove-title">{t("removeAsk", { name: project?.name ?? "" })}</p>
        <footer>
          <button onClick={() => setRemoving(false)}>{t("cancel")}</button>
          <button className="danger" onClick={() => { setRemoving(false); void act(async () => { await client.remove(); await loadState(); setToast({ text: t("removed") }); }); }}>
            {t("removeYes")}
          </button>
        </footer>
      </dialog>
    </div>
  );
}
