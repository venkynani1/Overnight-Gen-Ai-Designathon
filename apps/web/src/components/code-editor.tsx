"use client";
import Editor, { loader } from "@monaco-editor/react";
import { useEffect, useRef, useState } from "react";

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
      className={"h-full w-full resize-none bg-slate-950 p-3 font-mono text-slate-100 outline-none" + (locked && readOnly ? " select-none" : "")} style={{ fontSize }} /></div>;
  }
  return (
    <div className="h-full w-full" {...guard}><Editor height="100%" language={language} path={path} theme={theme} value={value} onChange={(v) => onChange(v ?? "")}
      loading={<div className="p-4 text-sm text-slate-400">Loading editor…</div>}
      onMount={(ed) => {
        ed.onDidPaste((e) => { const t = ed.getModel()?.getValueInRange(e.range) || ""; if (t.length > 200) onLargePaste?.(t.length, t.split("\n").length); });
        if (locked) ed.onDidChangeCursorSelection((e) => {   // read-only code cannot be selected
          if (ro.current && !e.selection.isEmpty()) ed.setSelection({ startLineNumber: e.selection.positionLineNumber, startColumn: e.selection.positionColumn, endLineNumber: e.selection.positionLineNumber, endColumn: e.selection.positionColumn });
        });
      }}
      options={{ readOnly, contextmenu: !locked, dragAndDrop: !locked, selectionHighlight: !locked, fontSize, folding: true, matchBrackets: "always", autoIndent: "full", bracketPairColorization: { enabled: true }, quickSuggestions: true, minimap: { enabled: false }, scrollBeyondLastLine: false, tabSize: 4, automaticLayout: true, ariaLabel: "Python code editor", wordWrap: "on", renderWhitespace: "boundary" }} /></div>
  );
}
