import { defaultKeymap, history, historyKeymap } from "@codemirror/commands";
import { markdown } from "@codemirror/lang-markdown";
import { HighlightStyle, StreamLanguage, syntaxHighlighting } from "@codemirror/language";
import { stex } from "@codemirror/legacy-modes/mode/stex";
import { highlightSelectionMatches, search, searchKeymap } from "@codemirror/search";
import { ChangeSet, Compartment, EditorState, StateEffect, StateField } from "@codemirror/state";
import { Decoration, type DecorationSet, EditorView, keymap } from "@codemirror/view";
import { tags } from "@lezer/highlight";
import { useEffect, useImperativeHandle, useRef, type Ref } from "react";
import { singleChange } from "./text";

export interface Range { from: number; to: number; className: string }
export interface EditorHandle {
  text(): string;
  selection(): [number, number];
  replace(text: string): void;
  reveal(from: number, to: number): void;
  /** No typing while the server rewrites the text, or those keystrokes would be lost. */
  freeze(on: boolean): void;
}

const setRanges = StateEffect.define<Range[]>();
const ranges = StateField.define<DecorationSet>({
  create: () => Decoration.none,
  update(value, transaction) {
    for (const effect of transaction.effects)
      if (effect.is(setRanges)) {
        const limit = transaction.newDoc.length;
        return Decoration.set(
          effect.value
            .filter((r) => r.from < r.to && r.to <= limit)
            .map((r) => Decoration.mark({ class: r.className }).range(r.from, r.to)),
          true,
        );
      }
    return value.map(transaction.changes);
  },
  provide: (field) => EditorView.decorations.from(field),
});

const look = HighlightStyle.define([
  { tag: tags.heading1, fontSize: "1.55em", fontWeight: "640", lineHeight: "1.3" },
  { tag: tags.heading2, fontSize: "1.25em", fontWeight: "640", lineHeight: "1.4" },
  { tag: tags.heading, fontWeight: "640" },
  { tag: tags.strong, fontWeight: "700" },
  { tag: tags.emphasis, fontStyle: "italic" },
  { tag: [tags.processingInstruction, tags.comment, tags.bracket, tags.meta], color: "var(--faint)" },
  { tag: [tags.keyword, tags.tagName, tags.atom], color: "var(--pencil)" },
]);

/** Where a position of the saved text is now. */
function mapper(base: string, editor: EditorView): (position: number) => number {
  const now = editor.state.doc.toString();
  if (now === base) return (position) => position;
  const changes = ChangeSet.of(singleChange(base, now), base.length);
  return (position) => changes.mapPos(Math.min(position, base.length));
}

const language = (path: string) => (path.endsWith(".md") ? markdown() : StreamLanguage.define(stex));

interface Props {
  ref: Ref<EditorHandle>;
  path: string;
  /** The saved text. Ranges refer to it, even while the editor holds newer, unsaved text. */
  base: string;
  label: string;
  ranges: Range[];
  onChange(text: string): void;
  onSave(): void;
  onPoint(position: number): void;
}

export function Editor({ ref, path, base, label, ranges: marks, onChange, onSave, onPoint }: Props) {
  const host = useRef<HTMLDivElement>(null);
  const view = useRef<EditorView>(null);
  const latest = useRef({ onChange, onSave, onPoint });
  latest.current = { onChange, onSave, onPoint };
  const attributes = useRef(new Compartment());
  const frozen = useRef(new Compartment());

  useEffect(() => {
    const editor = new EditorView({
      parent: host.current!,
      state: EditorState.create({
        doc: base,
        extensions: [
          history(),
          search({ top: true }),
          highlightSelectionMatches(),
          keymap.of([
            { key: "Mod-s", preventDefault: true, run: () => (latest.current.onSave(), true) },
            ...searchKeymap, ...defaultKeymap, ...historyKeymap,
          ]),
          EditorView.lineWrapping,
          language(path),
          syntaxHighlighting(look),
          ranges,
          attributes.current.of([]),
          frozen.current.of([]),
          EditorView.updateListener.of((update) => {
            if (update.docChanged) latest.current.onChange(update.state.doc.toString());
            else if (update.selectionSet && update.state.selection.main.empty && update.transactions.some((t) => t.isUserEvent("select.pointer")))
              latest.current.onPoint(update.state.selection.main.head);
          }),
        ],
      }),
    });
    view.current = editor;
    return () => editor.destroy();
    // The parent remounts the editor per file, so the first text and path are enough.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    view.current?.dispatch({
      effects: attributes.current.reconfigure(EditorView.contentAttributes.of({ "aria-label": label, tabindex: "0" })),
    });
  }, [label]);

  useEffect(() => {
    const editor = view.current;
    if (!editor) return;
    const at = mapper(base, editor);
    editor.dispatch({ effects: setRanges.of(marks.map((m) => ({ ...m, from: at(m.from), to: at(m.to) }))) });
  }, [marks, base]);

  useImperativeHandle(ref, () => ({
    text: () => view.current?.state.doc.toString() ?? "",
    selection: () => {
      const main = view.current?.state.selection.main;
      return [main?.from ?? 0, main?.to ?? 0];
    },
    replace: (text) => {
      const editor = view.current;
      if (!editor) return;
      const change = singleChange(editor.state.doc.toString(), text);
      if (change.from !== change.to || change.insert) editor.dispatch({ changes: change });
    },
    reveal: (from, to) => {
      const editor = view.current;
      if (!editor || to > base.length) return;
      const target = mapper(base, editor)(from);
      editor.dispatch({ selection: { anchor: target }, effects: EditorView.scrollIntoView(target, { y: "center" }) });
    },
    freeze: (on) =>
      view.current?.dispatch({ effects: frozen.current.reconfigure(on ? EditorState.readOnly.of(true) : []) }),
  }));

  return <div className="editor" ref={host} />;
}
