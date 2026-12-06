"use client";
import Editor, { loader } from "@monaco-editor/react";

// The editor's files are served by HexaIQ (copied at build time), never fetched from a public CDN.
loader.config({ paths: { vs: "/monaco/vs" } });
import { useEffect, useRef, useState } from "react";

const NIGHT = {
  base: "vs-dark" as const, inherit: true,
  rules: [
    { token: "comment", foreground: "5c6799", fontStyle: "italic" }, { token: "keyword", foreground: "c792ff" }, { token: "string", foreground: "ffcf7a" },
    { token: "number", foreground: "7fd8ff" }, { token: "type", foreground: "7fd8ff" }, { token: "identifier", foreground: "e2e6fa" },
    { token: "delimiter", foreground: "8f99cb" }, { token: "function", foreground: "d7f12c" }, { token: "predefined", foreground: "d7f12c" },
  ],
  colors: {
    "editor.background": "#0a1029", "editor.foreground": "#e2e6fa", "editorLineNumber.foreground": "#3a4578", "editorLineNumber.activeForeground": "#a9b1dd",
    "editor.lineHighlightBackground": "#10173a", "editor.lineHighlightBorder": "#00000000", "editorCursor.foreground": "#d7f12c",
    "editor.selectionBackground": "#2f49ff55", "editor.inactiveSelectionBackground": "#2f49ff2a", "editorIndentGuide.background1": "#19214d", "editorIndentGuide.activeBackground1": "#3a4578",
    "editorWhitespace.foreground": "#1d265a", "editorBracketMatch.background": "#2f49ff33", "editorBracketMatch.border": "#7f8dff",
    "scrollbarSlider.background": "#28326580", "scrollbarSlider.hoverBackground": "#3a4580", "editorGutter.background": "#0a1029", "editorWidget.background": "#0f1638",
  },
};
const DAY = { base: "vs" as const, inherit: true, rules: [{ token: "keyword", foreground: "6d28d9" }, { token: "string", foreground: "b45309" }], colors: { "editor.background": "#fbfbff", "editorCursor.foreground": "#2f49ff" } };

/** Monaco editor with an accessible plain-textarea fallback if the editor assets cannot load. */
export function CodeEditor({ value, onChange, readOnly, fontSize, onLargePaste, language = "python", path = "src/solution.py", theme = "vs-dark", locked, onBlocked }: { value: string; onChange: (v: string) => void; readOnly?: boolean; fontSize: number; onLargePaste?: (chars: number, lines: number) => void; language?: string; path?: string; theme?: string;
  /** Assessment mode: no copy, cut or paste, no context menu, and no selection while the editor is read-only. */
  locked?: boolean; onBlocked?: (kind: "copy" | "cut" | "paste") => void }) {
  const [failed, setFailed] = useState(false);
  const ro = useRef(readOnly); ro.current = readOnly;
  useEffect(() => {
    const t = setTimeout(() => setFailed((f) => f), 0);
    loader.init().catch(() => setFailed(true));
    return () => clearTimeout(t);
  }, []);
  const guard = locked ? {
    onCopyCapture: (e: React.ClipboardEvent) => { e.preventDefault(); e.stopPropagation(); onBlocked?.("copy"); },
    onCutCapture: (e: React.ClipboardEvent) => { e.preventDefault(); e.stopPropagation(); onBlocked?.("cut"); },
    onPasteCapture: (e: React.ClipboardEvent) => { e.preventDefault(); e.stopPropagation(); onBlocked?.("paste"); },
    onDropCapture: (e: React.DragEvent) => { e.preventDefault(); e.stopPropagation(); onBlocked?.("paste"); },
    onContextMenuCapture: (e: React.MouseEvent) => e.preventDefault(),
  } : {};
  if (failed) {
    return <div className="h-full w-full" {...guard}><textarea aria-label="Code editor (plain mode)" spellCheck={false} readOnly={readOnly} value={value} onChange={(e) => onChange(e.target.value)}
      onPaste={(e) => { const t = e.clipboardData.getData("text"); if (t.length > 200) onLargePaste?.(t.length, t.split("\n").length); }}
      className={"h-full w-full resize-none bg-[#0a1029] p-3 font-mono text-slate-100 outline-none" + (locked && readOnly ? " select-none" : "")} style={{ fontSize }} /></div>;
  }
  return (
    <div className="h-full w-full" {...guard}><Editor height="100%" language={language} path={path} theme={theme === "light" ? "hexaiq-day" : "hexaiq-night"}
      beforeMount={(monaco) => { monaco.editor.defineTheme("hexaiq-night", NIGHT); monaco.editor.defineTheme("hexaiq-day", DAY); }} value={value} onChange={(v) => onChange(v ?? "")}
      loading={<div className="space-y-2 p-5" aria-label="Loading editor"><div className="skeleton h-3 w-1/3" /><div className="skeleton h-3 w-1/2" /><div className="skeleton h-3 w-2/5" /></div>}
      onMount={(ed) => {
        ed.onDidPaste((e) => { const t = ed.getModel()?.getValueInRange(e.range) || ""; if (t.length > 200) onLargePaste?.(t.length, t.split("\n").length); });
        if (locked) ed.onDidChangeCursorSelection((e) => {   // read-only code cannot be selected
          if (ro.current && !e.selection.isEmpty()) ed.setSelection({ startLineNumber: e.selection.positionLineNumber, startColumn: e.selection.positionColumn, endLineNumber: e.selection.positionLineNumber, endColumn: e.selection.positionColumn });
        });
      }}
      options={{ fontFamily: "'JetBrains Mono Variable', ui-monospace, Menlo, monospace", fontLigatures: false, lineHeight: 1.65, padding: { top: 14, bottom: 14 }, smoothScrolling: true,
        cursorBlinking: "smooth", cursorSmoothCaretAnimation: "on", renderLineHighlight: "all", guides: { indentation: true, bracketPairs: true }, scrollbar: { verticalScrollbarSize: 10, horizontalScrollbarSize: 10 },
        readOnly, contextmenu: !locked, dragAndDrop: !locked, selectionHighlight: !locked, fontSize, folding: true, matchBrackets: "always", autoIndent: "full", bracketPairColorization: { enabled: true }, quickSuggestions: true, minimap: { enabled: false }, scrollBeyondLastLine: false, tabSize: 4, automaticLayout: true, ariaLabel: "Python code editor", wordWrap: "on", renderWhitespace: "selection" }} /></div>
  );
}
