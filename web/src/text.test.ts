import { describe, expect, it } from "vitest";
import type { Token } from "./api";
import { answerOnly, collate, diff, marked, offsets, paragraphAt, segments, singleChange, words } from "./text";

const token = (text: string, raw: string, kind: Token["kind"] = "number"): Token => {
  const start = [...text.slice(0, text.indexOf(raw))].length;
  return { kind, value: raw, start, end: start + [...raw].length };
};

describe("offsets", () => {
  it("is the identity for ordinary text", () => {
    expect(offsets("中文 abc").toUnits(4)).toBe(4);
  });
  it("converts around characters outside the basic plane", () => {
    const text = "a𝑥b𝑦c";
    const at = offsets(text);
    for (let point = 0; point <= 5; point++) expect(at.toPoints(at.toUnits(point))).toBe(point);
    expect(text.slice(at.toUnits(2), at.toUnits(3))).toBe("b");
  });
});

describe("diff", () => {
  const rebuild = (a: string, b: string) => {
    const edits = diff(words(a), words(b));
    return [
      edits.filter((e) => e.type !== "added").map((e) => e.value).join(""),
      edits.filter((e) => e.type !== "removed").map((e) => e.value).join(""),
    ];
  };
  it.each([
    ["", ""], ["a b", ""], ["", "a b"], ["one two three", "one 2 three"], ["温度降低 1.8 °C。", "气温下降了 1.8 °C。"],
    ["same same same", "same same"], ["a𝑥 (b)", "(b) a𝑥"],
  ])("rebuilds both sides of %j and %j", (a, b) => expect(rebuild(a, b)).toEqual([a, b]));
  it("falls back for huge inputs", () => {
    const a = Array.from({ length: 2100 }, (_, i) => `a${i}`);
    const b = Array.from({ length: 2100 }, (_, i) => `b${i}`);
    expect(diff(a, b)).toHaveLength(4200);
  });
});

describe("collate", () => {
  it("keeps equal facts in one column", () => {
    const [a, b] = ["It took 5 ms.", "Only 5 ms passed."];
    expect(collate(a, b, [token(a, "5 ms")], [token(b, "5 ms")])).toMatchObject([{ before: "5 ms", after: "5 ms", state: "kept" }]);
  });
  it("puts a changed fact opposite its rival", () => {
    const [a, b] = ["from 2.1 to 0.3 after 7", "from 2.1 to 0.2 after 7"];
    const pairs = collate(a, b, ["2.1", "0.3", "7"].map((v) => token(a, v)), ["2.1", "0.2", "7"].map((v) => token(b, v)));
    expect(pairs[1]).toMatchObject({ before: "0.3", after: "0.2", state: "changed" });
    expect(pairs.map((p) => p.state)).toEqual(["kept", "changed", "kept"]);
  });
  it("shows missing, new and moved facts", () => {
    const [a, b] = ["1 then 2 [@k]", "2 then 1 $x$"];
    const pairs = collate(
      a, b,
      [token(a, "1"), token(a, "2"), token(a, "@k", "citation")],
      [token(b, "2"), token(b, "1"), token(b, "$x$", "formula")],
    );
    expect(pairs.map((p) => p.state).sort()).toEqual(["changed", "changed", "kept", "moved"]);
    expect(pairs).toContainEqual(expect.objectContaining({ before: "@k", after: null, state: "changed" }));
    expect(pairs).toContainEqual(expect.objectContaining({ before: null, after: "$x$", state: "changed" }));
  });
});

it("marks changes and facts without losing text", () => {
  const [a, b] = ["The 𝑥 took 5 ms.", "The 𝑥 needed 5 ms."];
  const [left, right] = marked(a, b, [token(a, "5 ms")], [token(b, "5 ms")]);
  expect(left.map((s) => s.text).join("")).toBe(a);
  expect(right.filter((s) => s.marks.includes("changed")).map((s) => s.text)).toEqual(["needed"]);
  expect(right.find((s) => s.marks.includes("locked"))?.text).toBe("5 ms");
  expect(segments("ab", [])).toEqual([{ text: "ab", marks: [] }]);
});

it("finds the paragraph at a position", () => {
  const text = "# Head\n\nOne two.\nThree.\n\nLast.";
  expect(text.slice(...paragraphAt(text, 12)!)).toBe("One two.\nThree.");
  expect(text.slice(...paragraphAt(text, 0)!)).toBe("# Head");
  expect(text.slice(...paragraphAt(text, text.length)!)).toBe("Last.");
  expect(paragraphAt("  ", 1)).toBeNull();
});

it.each([["abc", "abXc"], ["aaa", "aa"], ["", "x"], ["same", "same"]])("replaces %j by %j in one change", (a, b) => {
  const c = singleChange(a, b);
  expect(a.slice(0, c.from) + c.insert + a.slice(c.to)).toBe(b);
});

describe("answerOnly", () => {
  it.each([
    ["好的，改写如下：\n\n“泵运行了 36 小时。”", "泵运行了 36 小时。"],
    ["Here is the revised passage:\n```\nIt ran for 36 h.\n```", "It ran for 36 h."],
    ["It ran for 36 h.", "It ran for 36 h."],
    ['Here’s the rewrite: "It ran for 36 h."', "It ran for 36 h."],
    ['Sure! Here is a version:\n\n"It ran for 36 h."\n\nLet me know if you want it shorter.', "It ran for 36 h."],
    ["改写：\n泵运行了 36 小时。\n\n如果需要更正式的版本，请告诉我。", "泵运行了 36 小时。"],
    ["Let me know.", "Let me know."],
    ["Absolutely! Here's a clearer version:\n\nIt ran for 36 h.", "It ran for 36 h."],
    ["当然可以！\n\n泵运行了 36 小时。", "泵运行了 36 小时。"],
    ["改写如下：泵运行了 36 小时。", "泵运行了 36 小时。"],
    ["泵运行了 36 小时。\n以上结果表明泵是可靠的。", "泵运行了 36 小时。\n以上结果表明泵是可靠的。"],
    ["泵运行了 36 小时。\n如果温度升高，流量会下降。", "泵运行了 36 小时。\n如果温度升高，流量会下降。"],
    ["Here's the revised passage: It ran for 36 h.", "It ran for 36 h."],
    ["好的，修改后的句子如下：泵运行了 36 小时。", "泵运行了 36 小时。"],
    ["泵运行了 36 小时。\n需要我再精简一些吗？", "泵运行了 36 小时。"],
    ["泵运行了 36 小时。\n需要我们进一步研究。", "泵运行了 36 小时。\n需要我们进一步研究。"],
    ["泵运行了 36 小时。\n希望这项研究能帮助设计者。", "泵运行了 36 小时。\n希望这项研究能帮助设计者。"],
    ["泵运行了 36 小时。\n我保留了对照组。", "泵运行了 36 小时。\n我保留了对照组。"],
    ["The revised model has two parts: a pump and a valve.", "The revised model has two parts: a pump and a valve."],
    ['"One" and "two"', '"One" and "two"'],
  ])("takes the passage out of %j", (answer, passage) => {
    expect(answerOnly(answer, "The pump ran for 36 h.").text).toBe(passage);
  });
  it("says what it left out", () => {
    expect(answerOnly("Sure, here it is:\nIt ran.\n\nHope this helps!", "It worked.").left).toEqual(["Sure, here it is:", "Hope this helps!"]);
  });
  it("keeps quotation marks that the original has", () => {
    expect(answerOnly('"It ran."', '"It worked."').text).toBe('"It ran."');
  });
});
