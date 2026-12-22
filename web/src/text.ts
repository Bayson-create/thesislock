/** Pure text helpers: offsets, diffs and the alignment of locked facts. */
import type { Token } from "./api";

const ASTRAL = /[\u{10000}-\u{10FFFF}]/u;

/** The server counts code points, the browser counts UTF-16 units. They differ after characters such as 𝑥. */
export function offsets(text: string): { toUnits(point: number): number; toPoints(unit: number): number } {
  if (!ASTRAL.test(text)) return { toUnits: (n) => n, toPoints: (n) => n };
  const starts: number[] = [];
  for (let i = 0; i < text.length; i += (text.codePointAt(i) ?? 0) > 0xffff ? 2 : 1) starts.push(i);
  starts.push(text.length);
  return {
    toUnits: (point) => starts[Math.min(point, starts.length - 1)] ?? text.length,
    toPoints: (unit) => {
      let low = 0;
      let high = starts.length - 1;
      while (low < high) {
        const middle = (low + high) >> 1;
        if ((starts[middle] ?? 0) < unit) low = middle + 1;
        else high = middle;
      }
      return low;
    },
  };
}

export type Edit<T> = { type: "same" | "removed" | "added"; value: T };

/** Longest common subsequence. Falls back to a plain replacement when the table would get too large. */
export function diff<T>(before: T[], after: T[], same: (a: T, b: T) => boolean = Object.is): Edit<T>[] {
  let head = 0;
  while (head < before.length && head < after.length && same(before[head]!, after[head]!)) head++;
  let tail = 0;
  while (
    tail < before.length - head &&
    tail < after.length - head &&
    same(before[before.length - 1 - tail]!, after[after.length - 1 - tail]!)
  )
    tail++;
  const a = before.slice(head, before.length - tail);
  const b = after.slice(head, after.length - tail);
  const middle: Edit<T>[] = [];
  if (a.length * b.length > 4_000_000) {
    middle.push(...a.map((value) => ({ type: "removed" as const, value })));
    middle.push(...b.map((value) => ({ type: "added" as const, value })));
  } else {
    const width = b.length + 1;
    const table = new Uint32Array((a.length + 1) * width);
    for (let i = a.length - 1; i >= 0; i--)
      for (let j = b.length - 1; j >= 0; j--)
        table[i * width + j] = same(a[i]!, b[j]!)
          ? table[(i + 1) * width + j + 1]! + 1
          : Math.max(table[(i + 1) * width + j]!, table[i * width + j + 1]!);
    let i = 0;
    let j = 0;
    while (i < a.length || j < b.length) {
      if (i < a.length && j < b.length && same(a[i]!, b[j]!)) {
        middle.push({ type: "same", value: a[i]! });
        i++;
        j++;
      } else if (j >= b.length || (i < a.length && table[(i + 1) * width + j]! >= table[i * width + j + 1]!))
        middle.push({ type: "removed", value: a[i++]! });
      else middle.push({ type: "added", value: b[j++]! });
    }
  }
  const keep = (value: T): Edit<T> => ({ type: "same", value });
  return [...before.slice(0, head).map(keep), ...middle, ...before.slice(before.length - tail).map(keep)];
}

/** Words, single CJK characters, spaces and punctuation. */
export const words = (text: string): string[] =>
  text.match(/[\p{Script=Han}]|[\p{L}\p{N}]+(?:[.'’-][\p{L}\p{N}]+)*|\s+|[^\p{L}\p{N}\s]/gu) ?? [];

export type Mark = "changed" | "locked" | "broken";
export interface Segment { text: string; marks: Mark[] }

/** Split `text` at every range border and tag each piece with the marks that cover it. */
export function segments(text: string, ranges: { start: number; end: number; mark: Mark }[]): Segment[] {
  const cuts = [...new Set([0, text.length, ...ranges.flatMap((r) => [r.start, r.end])])].sort((a, b) => a - b);
  return cuts.slice(0, -1).map((start, i) => ({
    text: text.slice(start, cuts[i + 1]),
    marks: [...new Set(ranges.filter((r) => r.start <= start && start < r.end).map((r) => r.mark))],
  }));
}

/** Both sides of a rewrite with changed words and locked facts marked. */
export function marked(before: string, after: string, left: Token[], right: Token[]): [Segment[], Segment[]] {
  const broken = collate(before, after, left, right).filter((pair) => pair.state === "changed");
  const edits = diff(words(before), words(after));
  const side = (text: string, type: "removed" | "added", tokens: Token[], wrong: (Place | null)[]): Segment[] => {
    const at = offsets(text);
    const ranges = tokens.map((t) => ({ start: at.toUnits(t.start), end: at.toUnits(t.end), mark: "locked" as Mark }));
    ranges.unshift(...wrong.flatMap((place) => (place ? [{ ...place, mark: "broken" as Mark }] : [])));
    let position = 0;
    for (const edit of edits) {
      if (edit.type !== "same" && edit.type !== type) continue;
      const end = position + edit.value.length;
      if (edit.type === type) {
        const last = ranges.at(-1);
        // A changed fact already has a mark of its own.
        const blank = !edit.value.trim() || wrong.some((place) => place && position < place.end && end > place.start);
        // One mark for a run of changed words, without the spaces at its ends.
        if (last?.mark === "changed" && !blank && !text.slice(last.end, position).trim()) last.end = end;
        else if (!blank) ranges.push({ start: position, end, mark: "changed" });
      }
      position = end;
    }
    return segments(text, ranges);
  };
  return [
    side(before, "removed", left, broken.map((pair) => pair.from)),
    side(after, "added", right, broken.map((pair) => pair.to)),
  ];
}

export interface Place { start: number; end: number }
export interface Pair {
  before: string | null; after: string | null; state: "kept" | "moved" | "changed";
  /** Where the fact stands on each side. */
  from: Place | null; to: Place | null;
}

/** Pair the locked facts of both sides, in reading order, so they can be drawn as aligned columns. */
export function collate(before: string, after: string, left: Token[], right: Token[]): Pair[] {
  const raw = (text: string, tokens: Token[]) => {
    const at = offsets(text);
    return tokens.map((t) => {
      const place = { start: at.toUnits(t.start), end: at.toUnits(t.end) };
      return { id: `${t.kind}:${t.value}`, kind: t.kind, place, text: text.slice(place.start, place.end).replace(/\s+/g, " ") };
    });
  };
  const a = raw(before, left);
  const b = raw(after, right);
  const edits = diff(a, b, (x, y) => x.id === y.id);
  const added = edits.filter((e) => e.type === "added").map((e) => e.value);
  const take = (test: (t: (typeof b)[number]) => boolean) => {
    const index = added.findIndex(test);
    return index < 0 ? undefined : added.splice(index, 1)[0];
  };
  const matched = new Map<(typeof a)[number], (typeof b)[number]>();
  const removed = edits.filter((e) => e.type === "removed").map((e) => e.value);
  for (const token of removed) {
    const twin = take((t) => t.id === token.id);
    if (twin) matched.set(token, twin);
  }
  const moved = new Set(matched.keys());
  for (const token of removed)
    if (!matched.has(token)) {
      const rival = take((t) => t.kind === token.kind);
      if (rival) matched.set(token, rival);
    }
  const single = new Set(added);
  const pairs: Pair[] = [];
  let i = 0;
  let j = 0;
  for (const { type, value } of edits) {
    if (type === "same") {
      const [one, two] = [a[i++]!, b[j++]!];
      pairs.push({ before: one.text, after: two.text, state: "kept", from: one.place, to: two.place });
    }
    else if (type === "removed") {
      i++;
      pairs.push({
        before: value.text,
        after: matched.get(value)?.text ?? null,
        state: moved.has(value) ? "moved" : "changed",
        from: value.place,
        to: matched.get(value)?.place ?? null,
      });
    } else {
      j++;
      if (single.has(value)) pairs.push({ before: null, after: value.text, state: "changed", from: null, to: value.place });
    }
  }
  return pairs;
}

/** The rewrite with every changed fact set back, or null when one was dropped or invented. */
export function putBack(before: string, after: string, left: Token[], right: Token[]): string | null {
  const wrong = collate(before, after, left, right).filter((pair) => pair.state === "changed");
  if (!wrong.length || wrong.some((pair) => !pair.from || !pair.to)) return null;
  return wrong
    .sort((a, b) => b.to!.start - a.to!.start)
    .reduce((text, { from, to }) => text.slice(0, to!.start) + before.slice(from!.start, from!.end) + text.slice(to!.end), after);
}

const PREAMBLE = /^(?:(?:当然可以|当然|好的|没问题|sure|certainly|absolutely|of course)[！!。.]\s*\n+|(?:[^\n：:]{0,10}[，,！!]\s*)?(?:改写|修改|润色)后?(?:的?(?:版本|句子|段落|文字))?(?:如下)?[:：]\s*|(?:好的|当然|没问题|以下是|下面是|改写|修改|润色|sure|certainly|absolutely|great|of course|here(?:'s|’s| is| are)|okay|the revised)[^\n]{0,80}[:：]\s*(?:\n+|(?=["“「]))|(?:[^\n:,!]{0,12}[,!]\s*)?here(?:'s|’s| is) (?:the|a|my) (?:revised|rewritten|clearer|improved|edited)(?: (?:passage|version|sentence|paragraph|text))?:\s*)/i;
const FAREWELL = /\n\s*(?:let me know|hope (?:this|that)|i hope|would you like|feel free|if you(?:'d|’d| would| want| need)|i(?:'ve|’ve| have) (?:kept|preserved|tightened|shortened)|如果[^\n]*(?:告诉我|我可以|随时)|如需[^\n]*(?:告诉我|我可以|随时)|(?:需要我|要不要我)[^\n]*[？?]\s*$|希望(?:这(?:个|样|版|次)|对你|能帮到)|我(?:已经?)?保留了[^\n]*(?:原文|数字|数据|引用|事实)|以上(?:是|为|就是)?(?:改写|修改|润色))[^\n]*$/i;
const QUOTES: Record<string, string> = { '"': '"', "“": "”", "「": "」", "‘": "’" };

/** The passage itself, without the greeting, code fence or quotation marks a chat model puts around it. */
export function answerOnly(answer: string, original: string): { text: string; left: string[] } {
  let text = answer.trim();
  const left: string[] = [];
  const cut = (pattern: RegExp) => {
    const found = pattern.test(original) ? null : pattern.exec(text);
    if (!found || found[0].length === text.length) return;
    left.push(found[0].trim());
    text = text.replace(pattern, "").trim();
  };
  cut(PREAMBLE);
  cut(FAREWELL);
  if (!original.startsWith("```")) text = text.replace(/^```[^\n]*\n([\s\S]*?)\n```$/, "$1").trim();
  const [first = "", last = ""] = [text[0], text.at(-1)];
  if (text.length > 2 && QUOTES[first] === last && original[0] !== first && !text.slice(1, -1).includes(first)) text = text.slice(1, -1).trim();
  return { text, left };
}

const HEADING = /^(#|\\(?:part|chapter|(?:sub)*section|documentclass|title|label|begin|end)\b)/;

/** The paragraph at a position, or the first one below it that is running text. */
export function proseAt(text: string, position: number): [number, number] | null {
  let range = paragraphAt(text, position);
  while (range && HEADING.test(text.slice(...range))) {
    const next = text.slice(range[1]).search(/\S/);
    if (next < 0) return paragraphAt(text, position);
    range = paragraphAt(text, range[1] + next + 1);
  }
  return range;
}

/** The paragraph around a position, without its surrounding space. */
export function paragraphAt(text: string, position: number): [number, number] | null {
  const before = text.lastIndexOf("\n\n", Math.max(0, position - 1));
  let start = before < 0 ? 0 : before + 2;
  const next = text.indexOf("\n\n", Math.max(position, start));
  let end = next < 0 ? text.length : next;
  while (start < end && /\s/.test(text[start]!)) start++;
  while (end > start && /\s/.test(text[end - 1]!)) end--;
  return start < end ? [start, end] : null;
}

/** The smallest single replacement that turns `before` into `after`, so the editor keeps its scroll position. */
export function singleChange(before: string, after: string): { from: number; to: number; insert: string } {
  let from = 0;
  while (from < before.length && from < after.length && before[from] === after[from]) from++;
  let tail = 0;
  while (
    tail < before.length - from &&
    tail < after.length - from &&
    before[before.length - 1 - tail] === after[after.length - 1 - tail]
  )
    tail++;
  return { from, to: before.length - tail, insert: after.slice(from, after.length - tail) };
}
