export type Verdict = "kept" | "confirm" | "blocked";
export type TokenKind = "number" | "citation" | "formula" | "reference" | "link" | "figure";
export interface Token { kind: TokenKind; value: string; start: number; end: number }
export interface Change { kind: TokenKind; change: "removed" | "added"; value: string; count: number }
export interface Risk {
  kind: "negation" | "certainty" | "relation" | "scope" | "bound" | "direction" | "effect" | "measure" | "content" | "repeat" | "name" | "order";
  before: string[];
  after: string[];
}
export interface Lock { verdict: Verdict; changes: Change[]; risks: Risk[]; before: Token[]; after: Token[] }
export interface Project { id: string; name: string; created_at: string; files?: number }
export interface FileInfo { path: string; version: number; errors: number; warnings: number; issues: number; fixes: number; suggestions: number; blocked: number }
export interface FileRow { path: string; content: string; version: number }
export interface Finding {
  rule: string;
  severity: "error" | "warning" | "info";
  start: number;
  end: number;
  data: Record<string, string | number>;
  fix: string | null;
}
export interface Suggestion {
  id: string;
  path: string;
  original: string;
  replacement: string;
  note: string;
  status: "open" | "accepted" | "dismissed" | "stale";
  source: "author" | "example" | "model" | "crossref";
  start: number;
  end: number;
  lock: Lock;
  /** Only of a handled rewrite: its passage has been changed since. */
  lost?: boolean;
}
export interface Version { version: number; reason: string; created_at: string; size: number; excerpt: string }
export interface Item { id: string; status: "pass" | "attention" | "not_judged"; data: Record<string, string | number> }
export interface State { version: string; demo: boolean; model: string | null; projects: Project[] }

export class ApiError extends Error {
  constructor(readonly code: string, readonly status: number, readonly data: Record<string, unknown> = {}) {
    super(code);
  }
}

async function request(method: string, url: string, body?: unknown): Promise<Response> {
  const raw = body instanceof Blob;
  let response: Response;
  try {
    response = await fetch(`/api${url}`, {
      method,
      headers: { "X-ThesisLock": "1", ...(body !== undefined && !raw && { "Content-Type": "application/json" }) },
      body: body === undefined ? undefined : raw ? body : JSON.stringify(body),
    });
  } catch {
    throw new ApiError("offline", 0);
  }
  if (!response.ok) {
    const data = (await response.json().catch(() => ({}))) as Record<string, unknown>;
    throw new ApiError(String(data.error ?? "unknown"), response.status, data);
  }
  return response;
}

async function call<T>(method: string, url: string, body?: unknown): Promise<T> {
  const response = await request(method, url, body);
  return (response.status === 204 ? undefined : await response.json()) as T;
}

/** Fetched first, so that a failure is reported and never announced as a success. */
async function download(url: string): Promise<void> {
  const response = await request("GET", url);
  const name = /filename\*=UTF-8''([^;]+)/.exec(response.headers.get("Content-Disposition") ?? "")?.[1];
  const link = document.createElement("a");
  link.href = URL.createObjectURL(await response.blob());
  link.download = decodeURIComponent(name ?? "thesis.zip");
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 60_000);
}

const q = encodeURIComponent;

export const api = {
  state: () => call<State>("GET", "/state"),
  importZip: (name: string, zip: Blob) => call<Project>("POST", `/import?name=${q(name)}`, zip),
  guard: (before: string, after: string) => call<Lock>("POST", "/guard", { before, after }),
  project: (id: string) => {
    const base = `/projects/${q(id)}`;
    return {
      id,
      exportZip: () => download(`${base}/export`),
      overview: () => call<{ project: Project; files: FileInfo[] }>("GET", base),
      remove: () => call<void>("DELETE", base),
      file: (path: string) => call<FileRow>("GET", `${base}/file?path=${q(path)}`),
      save: (path: string, content: string, base_version: number) =>
        call<FileRow>("PUT", `${base}/file`, { path, content, base_version }),
      findings: (path: string) =>
        call<{ version: number; findings: Finding[]; locks: [number, number][] }>("GET", `${base}/findings?path=${q(path)}`),
      fix: (path: string, rule: string, start: number, base_version: number) =>
        call<FileRow>("POST", `${base}/fix`, { path, rule, start, base_version }),
      suggestions: (path: string) => call<Suggestion[]>("GET", `${base}/suggestions?path=${q(path)}`),
      propose: (path: string, start: number, end: number, replacement: string, base_version: number, parent = "") =>
        call<Suggestion>("POST", `${base}/suggestions`, { path, start, end, replacement, base_version, parent }),
      accept: (id: string, confirm: boolean) => call<FileRow>("POST", `${base}/suggestions/${q(id)}/accept`, { confirm }),
      dismiss: (id: string) => call<void>("POST", `${base}/suggestions/${q(id)}/dismiss`),
      closed: (path: string) => call<Suggestion[]>("GET", `${base}/closed?path=${q(path)}`),
      withdraw: (id: string) => call<FileRow>("POST", `${base}/suggestions/${q(id)}/withdraw`),
      reopen: (id: string) => call<void>("POST", `${base}/suggestions/${q(id)}/reopen`),
      edit: (path: string, start: number, end: number, instruction: string, base_version: number) =>
        call<Suggestion>("POST", `${base}/edit`, { path, start, end, instruction, base_version }),
      review: (path: string) => call<{ added: number; dropped: number }>("POST", `${base}/review`, { path }),
      doi: () => call<{ checked: number; added: number; failed: number }>("POST", `${base}/doi`),
      versions: (path: string) => call<Version[]>("GET", `${base}/versions?path=${q(path)}`),
      version: (path: string, version: number) =>
        call<FileRow>("GET", `${base}/version?path=${q(path)}&version=${version}`),
      restore: (path: string, version: number, base_version: number) =>
        call<FileRow>("POST", `${base}/restore`, { path, version, base_version }),
      checklist: () => call<Item[]>("GET", `${base}/checklist`),
    };
  },
};
export type ProjectApi = ReturnType<typeof api.project>;
