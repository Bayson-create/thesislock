import messages from "../../src/thesislock/messages.json";
import type { Change, Finding, Item, Risk } from "./api";

const en = {
  files: "Files", text: "Text", review: "Review", rewrites: "Rewrites", issues: "Issues", versions: "Versions",
  checklist: "Checklist", project: "Thesis", importZip: "Import zip", exportZip: "Export", remove: "Delete thesis",
  removeAsk: "Delete “{name}” and all its versions?", removeYes: "Delete", cancel: "Cancel",
  toDark: "Dark theme", toLight: "Light theme", language: "中文", noProject: "No thesis yet", loading: "Loading",
  save: "Save", saved: "Saved", unsaved: "Not saved", version: "Version {n}", editor: "Text of {path}",
  rewrite: "Rewrite", newRewrite: "New rewrite", original: "Original", rewritten: "Rewrite",
  pasteHere: "Paste the rewritten passage", copyPrompt: "Copy prompt", copied: "Copied", addRewrite: "Add to review", putBack: "Put facts back", repairing: "Repair rewrite", exported: "Exported", otherFiles: "Other files", issueCount: "{n} to check", fixCount: "{n} fixable", removes: "removed", discarded: "Draft discarded", retry: "Try again",
  instruction: "Shorter and clearer", askModel: "Ask {model}", reviewModel: "Review with {model}", close: "Close",
  kept: "Facts kept", confirm: "Check meaning", blocked: "Facts changed", accept: "Accept",
  acceptChecked: "Meaning is right, accept", dismiss: "Dismiss", repair: "Edit by hand", aiMade: "AI-generated",
  noRewrites: "No open rewrites", noIssues: "No issues", noFacts: "No numbers, citations or formulas",
  facts: "Locked facts", missing: "missing", addedFact: "new", nothing: "none", moved: "moved",
  fix: "Fix", findDois: "Look up DOIs at Crossref", undo: "Undo", done: "Done", restored: "Version {n} restored",
  accepted: "Rewrite accepted", fixed: "Fixed", dismissed: "Dismissed", textChanged: "Text changed since", wordsAdded: "added {text}", wordsRemoved: "removed {text}",
  imported: "{name} imported", reviewDone: "{added} rewrites added, {dropped} dropped",
  doiDone: "{added} of {checked} DOIs found", doiPartial: "{added} of {checked} DOIs found, {failed} requests failed", restore: "Restore", current: "Current", noChange: "No difference",
  error: "Error", warning: "Warning", info: "Hint", pass: "Met", attention: "Not met", not_judged: "Yours to judge", colon: ": ",
  keepMine: "Keep mine", loadLatest: "Load latest", demo: "Demo", unchangedLines: "Unchanged lines: {n}", copyRewrite: "Copy rewrite", setAside: "Sentence changed, its rewrite is under Handled", removed: "Thesis deleted",
  reason_import: "Imported", reason_edit: "Edited", "reason_suggestion:author": "Rewrite accepted",
  "reason_suggestion:example": "Rewrite accepted", "reason_suggestion:model": "AI rewrite accepted",
  "reason_suggestion:crossref": "DOI added", reason_fix: "Fixed", reason_restore: "Restored version {n}",
  missingParts: "Missing: {names}", listComma: ", ", part_introduction: "introduction", part_background: "background", part_methods: "methods", part_results: "results", part_conclusion: "conclusion",
  item_structure: "Introduction, background, methods, results and conclusion", item_question: "Research question stated",
  item_limitations: "Limitations stated", item_future: "Future work stated", item_chapters: "Chapters",
  item_sources_listed: "Cited sources are listed", item_doi: "Articles have a DOI",
  item_vector_figures: "Figures are vector files", item_novelty: "Contribution is new",
  item_method_fit: "Method fits the question", item_claims_supported: "Sources support the claims",
  item_sources_read: "Sources were read",
  prompt: "Revise the passage below to be clearer and more concise. Keep every number, unit, citation, formula, cross-reference and link exactly as written. Do not strengthen or weaken any claim. Return only the revised passage.",
  working: "Working", keepAll: "Keep it", leftOut: "Left out: {text}", closed: "Handled", takeBack: "Take back", takenBack: "Back in review", inText: "Show in text", reason_withdraw: "Rewrite taken back",
  e_offline: "The server does not answer", e_version_conflict: "This file changed elsewhere",
  e_suggestion_closed: "This rewrite is already closed", e_facts_changed: "Facts changed, not accepted",
  e_needs_confirmation: "The meaning needs a check", e_anchor_ambiguous: "The passage now occurs more than once",
  e_anchor_missing: "The passage is no longer in the text", e_finding_gone: "This issue is already gone",
  e_no_change: "The rewrite equals the original", e_bad_selection: "Nothing is selected",
  e_passage_too_long: "The passage is too long", e_bad_path: "The zip contains an unsafe path",
  e_bad_archive: "This is not a readable zip", e_archive_too_large: "The zip is too large",
  e_archive_too_many_files: "The zip has too many files", e_archive_empty: "No .md, .tex or .bib file in the zip",
  e_not_utf8: "A file is not UTF-8", e_model_failed: "The model did not answer", e_model_unusable: "The model gave no usable answer",
  e_unknown: "Something went wrong",
} as const;

export type Key = keyof typeof en;
export type Lang = "en" | "zh";

// A missing or extra key fails the type check and therefore the build.
const zh: Record<Key, string> = {
  files: "文件", text: "正文", review: "审阅", rewrites: "改写", issues: "问题", versions: "版本",
  checklist: "清单", project: "论文", importZip: "导入 zip", exportZip: "导出", remove: "删除论文",
  removeAsk: "删除“{name}”及其全部版本？", removeYes: "删除", cancel: "取消",
  toDark: "深色", toLight: "浅色", language: "English", noProject: "还没有论文", loading: "载入中",
  save: "保存", saved: "已保存", unsaved: "未保存", version: "第 {n} 版", editor: "{path} 正文",
  rewrite: "改写", newRewrite: "新改写", original: "原文", rewritten: "改写",
  pasteHere: "粘贴改写后的段落", copyPrompt: "复制提示词", copied: "已复制", addRewrite: "加入待审", putBack: "改回原值", repairing: "修正改写", exported: "已导出", otherFiles: "其他文件", issueCount: "{n} 个问题", fixCount: "{n} 个可修复", removes: "删去", discarded: "已放弃草稿", retry: "重试",
  instruction: "更短、更清楚", askModel: "用 {model} 改写", reviewModel: "用 {model} 审阅", close: "关闭",
  kept: "事实未变", confirm: "核对意思", blocked: "事实被改", accept: "接受",
  acceptChecked: "意思无误，接受", dismiss: "忽略", repair: "手动改", aiMade: "内容由 AI 生成",
  noRewrites: "没有待处理的改写", noIssues: "没有问题", noFacts: "没有数字、引用或公式",
  facts: "锁定的事实", missing: "丢失", addedFact: "新增", nothing: "无", moved: "换位",
  fix: "修复", findDois: "到 Crossref 查 DOI", undo: "撤销", done: "完成", restored: "已恢复第 {n} 版",
  accepted: "已接受改写", fixed: "已修复", dismissed: "已忽略", textChanged: "原文后来改过", wordsAdded: "增加了 {text}", wordsRemoved: "删去了 {text}",
  imported: "已导入 {name}", reviewDone: "新增 {added} 条改写，丢弃 {dropped} 条",
  doiDone: "查到 {added} / {checked} 个 DOI", doiPartial: "查到 {added} / {checked} 个 DOI，{failed} 次请求失败", restore: "恢复", current: "当前", noChange: "没有差异",
  error: "错误", warning: "警告", info: "提示", pass: "满足", attention: "未满足", not_judged: "请自行判断", colon: "：",
  keepMine: "保留我的", loadLatest: "载入最新", demo: "演示", unchangedLines: "{n} 行未变", copyRewrite: "复制改写", setAside: "原句已改，改写移到了“已处理”", removed: "论文已删除",
  reason_import: "导入", reason_edit: "编辑", "reason_suggestion:author": "接受改写",
  "reason_suggestion:example": "接受改写", "reason_suggestion:model": "接受 AI 改写",
  "reason_suggestion:crossref": "补充 DOI", reason_fix: "修复", reason_restore: "恢复第 {n} 版",
  missingParts: "缺少：{names}", listComma: "、", part_introduction: "引言", part_background: "背景", part_methods: "方法", part_results: "结果", part_conclusion: "结论",
  item_structure: "有引言、背景、方法、结果和结论", item_question: "写明研究问题",
  item_limitations: "写明局限", item_future: "写明后续工作", item_chapters: "章数",
  item_sources_listed: "引用都有对应文献", item_doi: "期刊论文都有 DOI",
  item_vector_figures: "插图是矢量文件", item_novelty: "贡献是否新颖",
  item_method_fit: "方法是否适合问题", item_claims_supported: "文献是否支持论断",
  item_sources_read: "文献是否读过",
  prompt: "请把下面的段落改得更清楚、更简洁。所有数字、单位、引用、公式、交叉引用和链接必须原样保留。不得加强或减弱任何论断。只返回改写后的段落。",
  working: "进行中", keepAll: "保留", leftOut: "已去掉：{text}", closed: "已处理", takeBack: "放回待审", takenBack: "已放回待审", inText: "看原文", reason_withdraw: "撤回改写",
  e_offline: "服务器没有响应", e_version_conflict: "这个文件在别处被改过",
  e_suggestion_closed: "这条改写已经处理过", e_facts_changed: "事实被改动，未接受",
  e_needs_confirmation: "需要先核对意思", e_anchor_ambiguous: "原文现在出现了不止一次",
  e_anchor_missing: "正文里已经没有这段原文", e_finding_gone: "这个问题已经不在了",
  e_no_change: "改写与原文相同", e_bad_selection: "没有选中文字",
  e_passage_too_long: "选中的段落太长", e_bad_path: "压缩包里有不安全的路径",
  e_bad_archive: "这不是可读的 zip", e_archive_too_large: "压缩包太大",
  e_archive_too_many_files: "压缩包里文件太多", e_archive_empty: "压缩包里没有 .md、.tex 或 .bib 文件",
  e_not_utf8: "有文件不是 UTF-8", e_model_failed: "模型没有响应", e_model_unusable: "模型没有给出可用的回答",
  e_unknown: "出错了",
};

export const dictionaries = { en, zh } satisfies Record<Lang, Record<Key, string>>;
type Values = Record<string, string | number>;

export const fill = (template: string, values: Values = {}): string =>
  template.replace(/\{(\w+)\}/g, (all, name: string) => String(values[name] ?? all));

const upper = (text: string) => text.charAt(0).toUpperCase() + text.slice(1);

/** The terminal and the page share one wording file. */
type LockWord = keyof (typeof messages.lock)["en"];

export function translator(lang: Lang) {
  const t = (key: Key, values?: Values) => fill(dictionaries[lang][key], values);
  return {
    lang,
    t,
    rule: (f: Finding) => upper(fill(messages.rules[lang][f.rule as keyof (typeof messages.rules)["en"]] ?? f.rule, f.data)),
    lock: (word: Risk["kind"] | Change["kind"]) => upper(messages.lock[lang][word as LockWord]),
    side: (values: string[]) =>
      values.map((v) => (messages.groups[lang] as Record<string, string>)[v] ?? v).join(", ") || t("nothing"),
    /** One-sided changes are named as such: "added", not "none → x". */
    risk({ before, after }: { before: string[]; after: string[] }): string {
      if (!before.length) return t("wordsAdded", { text: this.side(after) });
      if (!after.length) return t("wordsRemoved", { text: this.side(before) });
      return `${this.side(before)} → ${this.side(after)}`;
    },
    failure: (code: string, path?: unknown) => {
      const key = `e_${code}` as Key;
      const text = key in dictionaries[lang] ? t(key) : t("e_unknown");
      return typeof path === "string" && path ? `${text} · ${path}` : text;
    },
    missing: (names: string) => t("missingParts", { names: names.split(",").map((name) => t(`part_${name}` as Key)).join(t("listComma")) }),
    item: (item: Item) => t(`item_${item.id}` as Key),
    reason: (reason: string) => {
      const [name, detail] = reason.split(":");
      if (name === "fix") return `${t("reason_fix")} ${detail}`;
      if (name === "restore") return t("reason_restore", { n: detail ?? "" });
      return t(`reason_${reason}` as Key);
    },
  };
}
export type Translator = ReturnType<typeof translator>;
