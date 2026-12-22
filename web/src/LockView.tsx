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

const Passage = ({ parts, side }: { parts: Segment[]; side: "del" | "ins" }) => {
  const Changed = side;
  return (
    <p className={`passage ${side}`}>
      {parts.map((part, i) => {
        const body = part.marks.includes("locked") ? <span className="fact">{part.text}</span> : part.text;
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
          <span className={pair.before ? "cell" : "cell gap"}>{pair.before ?? tr.t("addedFact")}</span>
          <span className="pin" {...(pair.state === "moved" && { role: "img", "aria-label": tr.t("moved") })}>
            <Icon name={pair.state === "kept" ? "lock" : pair.state === "moved" ? "swap" : "cross"} size={14} />
          </span>
          <span className={pair.after ? "cell" : "cell gap"}>{pair.after ?? tr.t("missing")}</span>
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
