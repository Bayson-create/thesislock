import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import messages from "../../src/thesislock/messages.json";
import type { Lock, Suggestion } from "./api";
import { dictionaries, translator } from "./i18n";
import { LockView } from "./LockView";
import { RewriteList } from "./Rewrites";

const before = "It took 5 ms.";
const after = "It took 6 ms.";
const blocked: Lock = {
  verdict: "blocked",
  changes: [],
  risks: [{ kind: "certainty", before: ["tentative"], after: [] }],
  before: [{ kind: "number", value: "5 ms", start: 8, end: 12 }],
  after: [{ kind: "number", value: "6 ms", start: 8, end: 12 }],
};
const item = (lock: Lock, source: Suggestion["source"]): Suggestion =>
  ({ id: "1", path: "a.md", original: before, replacement: after, note: "", source, start: 0, end: 13, lock });
const list = (s: Suggestion, lang: "en" | "zh" = "en") => {
  const nothing = () => undefined;
  return renderToStaticMarkup(
    <RewriteList items={[s]} active="1" tr={translator(lang)} busy={false} onOpen={nothing} onAccept={nothing} onDismiss={nothing} onRepair={nothing} />,
  );
};

describe("wording", () => {
  it("uses the same placeholders in both languages", () => {
    const holes = (s: string) => [...s.matchAll(/\{\w+\}/g)].map((m) => m[0]).sort();
    for (const key of Object.keys(dictionaries.en) as (keyof typeof dictionaries.en)[])
      expect(holes(dictionaries.zh[key]), key).toEqual(holes(dictionaries.en[key]));
  });
  it("covers every rule in both languages", () => {
    expect(Object.keys(messages.rules.zh)).toEqual(Object.keys(messages.rules.en));
  });
  it("turns unknown failures into a plain message", () => {
    expect(translator("en").failure("nope")).toBe("Something went wrong");
    expect(translator("zh").reason("restore:3")).toBe("恢复第 3 版");
  });
});

describe("rewrites", () => {
  it("offers no way to accept changed facts", () => {
    const html = list(item(blocked, "author"));
    expect(html).toContain("Facts changed");
    expect(html).toContain("Repair");
    expect(html).not.toContain("Accept");
  });
  it("asks for a check when the meaning may have changed", () => {
    expect(list(item({ ...blocked, verdict: "confirm" }, "author"))).toContain("Meaning is right, accept");
  });
  it("labels only text that a model wrote", () => {
    expect(list(item(blocked, "model"), "zh")).toContain("内容由 AI 生成");
    expect(list(item(blocked, "author"), "zh")).not.toContain("AI");
  });
  it("draws both values in one column", () => {
    const html = renderToStaticMarkup(<LockView lock={blocked} before={before} after={after} tr={translator("en")} />);
    expect(html).toMatch(/<li class="changed"><span class="cell">5 ms<\/span>.*<span class="cell">6 ms<\/span><\/li>/);
    expect(html).toContain("<b>tentative</b> → <b>none</b>");
  });
});
