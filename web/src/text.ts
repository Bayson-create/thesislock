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

export type Mark = "changed" | "locked";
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
  const edits = diff(words(before), words(after));
  const side = (text: string, type: "removed" | "added", tokens: Token[]): Segment[] => {
    const at = offsets(text);
    const ranges = tokens.map((t) => ({ start: at.toUnits(t.start), end: at.toUnits(t.end), mark: "locked" as Mark }));
    let position = 0;
    for (const edit of edits) {
      if (edit.type !== "same" && edit.type !== type) continue;
      const end = position + edit.value.length;
      if (edit.type === type) {
        const last = ranges.at(-1);
        const blank = !edit.value.trim();
        // One mark for a run of changed words, without the spaces at its ends.
        if (last?.mark === "changed" && !blank && !text.slice(last.end, position).trim()) last.end = end;
        else if (!blank) ranges.push({ start: position, end, mark: "changed" });
      }
      position = end;
    }
    return segments(text, ranges);
  };
  return [side(before, "removed", left), side(after, "added", right)];
}

export interface Pair { before: string | null; after: string | null; state: "kept" | "moved" | "changed" }

/** Pair the locked facts of both sides, in reading order, so they can be drawn as aligned columns. */
export function collate(before: string, after: string, left: Token[], right: Token[]): Pair[] {
  const raw = (text: string, tokens: Token[]) => {
    const at = offsets(text);
    return tokens.map((t) => ({
      id: `${t.kind}:${t.value}`,
      kind: t.kind,
      text: text.slice(at.toUnits(t.start), at.toUnits(t.end)).replace(/\s+/g, " "),
    }));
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
    if (type === "same") pairs.push({ before: a[i++]!.text, after: b[j++]!.text, state: "kept" });
    else if (type === "removed") {
      i++;
      pairs.push({
        before: value.text,
        after: matched.get(value)?.text ?? null,
        state: moved.has(value) ? "moved" : "changed",
      });
    } else {
      j++;
      if (single.has(value)) pairs.push({ before: null, after: value.text, state: "changed" });
    }
  }
  return pairs;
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
