import type { Lock, Verdict } from "./api";
import type { Translator } from "./i18n";
import { Icon, type IconName } from "./Icon";
import { collate, marked, type Segment } from "./text";

const SIGN: Record<Verdict, IconName> = { kept: "lock", confirm: "eye", blocked: "broken" };

export const VerdictChip = ({ verdict, tr }: { verdict: Verdict; tr: Translator }) => (
  <span className={`verdict ${verdict}`}>
    <Icon name={SIGN[verdict]} size={16} />
    {tr.t(verdict)}
  </span>
);

/** Short facts such as 0.3 °C stay on one line. */
const whole = (text: string) => (text.length < 18 ? text.replaceAll(" ", "\u00a0") : text);

export const Passage = ({ parts, side }: { parts: Segment[]; side: "del" | "ins" }) => {
  const Changed = side;
  return (
    <p className={`passage ${side}`}>
      {parts.map((part, i) => {
        const body = part.marks.includes("locked") ? <span className="fact">{part.text}</span> : part.text;
        if (part.marks.includes("broken")) return <span key={i} className="wrong">{part.text}</span>;
        return part.marks.includes("changed") ? <Changed key={i}>{body}</Changed> : <span key={i}>{body}</span>;
      })}
    </p>
  );
};

/** Each locked fact is one column: above as it was, below as it is now, held together by a pin. */
export function Collation({ lock, before, after, tr }: { lock: Lock; before: string; after: string; tr: Translator }) {
  const pairs = collate(before, after, lock.before, lock.after);
  if (!pairs.length) return <p className="quiet">{tr.t("noFacts")}</p>;
  return (
    <ol className="collation" aria-label={tr.t("facts")}>
      {pairs.map((pair, i) => (
        <li key={i} className={pair.state}>
          <span className={pair.before ? "cell" : "cell gap"}>{pair.before === null ? tr.t("addedFact") : whole(pair.before)}</span>
          <span className="pin" {...(pair.state === "moved" && { role: "img", "aria-label": tr.t("moved") })}>
            <Icon name={pair.state === "kept" ? "lock" : pair.state === "moved" ? "swap" : "cross"} size={16} />
          </span>
          <span className={pair.after ? "cell" : "cell gap"}>{pair.after === null ? tr.t("missing") : whole(pair.after)}</span>
        </li>
      ))}
    </ol>
  );
}

export function LockView({ lock, before, after, tr }: { lock: Lock; before: string; after: string; tr: Translator }) {
  const [left, right] = marked(before, after, lock.before, lock.after);
  return (
    <div className="lockview">
      <Passage parts={left} side="del" />
      <Collation lock={lock} before={before} after={after} tr={tr} />
      <Passage parts={right} side="ins" />
      {lock.risks.length > 0 && (
        <ul className="risks">
          {lock.risks.map((risk, i) => (
            <li key={i}>
              <Icon name="eye" size={16} />
              <span>
                {tr.lock(risk.kind)}
                {risk.kind !== "order" && (
                  <>
                    {": "}
                    <b>{tr.side(risk.before)}</b> → <b>{tr.side(risk.after)}</b>
                  </>
                )}
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

/** What a closed card has to say: the facts or the meaning at stake. */
export function Stakes({ lock, before, after, tr }: { lock: Lock; before: string; after: string; tr: Translator }) {
  const facts = collate(before, after, lock.before, lock.after).filter((pair) => pair.state === "changed");
  const rows = facts.length
    ? facts.map((pair) => [pair.before ?? tr.t("nothing"), pair.after ?? tr.t("missing")])
    : lock.risks.map((risk) => [tr.lock(risk.kind), risk.kind === "order" ? "" : `${tr.side(risk.before)} → ${tr.side(risk.after)}`]);
  if (!rows.length) return null;
  return (
    <span className={`stakes ${lock.verdict}`}>
      {rows.slice(0, 3).map(([one, two], i) => <span key={i}>{facts.length ? `${one} → ${two}` : [one, two].filter(Boolean).join(": ")}</span>)}
    </span>
  );
}
