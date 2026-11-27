"use client";
import Editor, { loader } from "@monaco-editor/react";
import { useEffect, useState } from "react";

/** Monaco editor with an accessible plain-textarea fallback if the editor assets cannot load. */
export function CodeEditor({ value, onChange, readOnly, fontSize, onLargePaste, language = "python", path = "src/solution.py", theme = "vs-dark" }: { value: string; onChange: (v: string) => void; readOnly?: boolean; fontSize: number; onLargePaste?: (chars: number, lines: number) => void; language?: string; path?: string; theme?: string }) {
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    const t = setTimeout(() => setFailed((f) => f), 0);
    loader.init().catch(() => setFailed(true));
    return () => clearTimeout(t);
  }, []);
  if (failed) {
    return <textarea aria-label="Code editor (plain mode)" spellCheck={false} readOnly={readOnly} value={value} onChange={(e) => onChange(e.target.value)}
      onPaste={(e) => { const t = e.clipboardData.getData("text"); if (t.length > 200) onLargePaste?.(t.length, t.split("\n").length); }}
      className="h-full w-full resize-none bg-slate-950 p-3 font-mono text-slate-100 outline-none" style={{ fontSize }} />;
  }
  return (
    <Editor height="100%" language={language} path={path} theme={theme} value={value} onChange={(v) => onChange(v ?? "")}
      loading={<div className="p-4 text-sm text-slate-400">Loading editor…</div>}
      onMount={(ed) => { ed.onDidPaste((e) => { const t = ed.getModel()?.getValueInRange(e.range) || ""; if (t.length > 200) onLargePaste?.(t.length, t.split("\n").length); }); }}
      options={{ readOnly, fontSize, folding: true, matchBrackets: "always", autoIndent: "full", bracketPairColorization: { enabled: true }, quickSuggestions: true, minimap: { enabled: false }, scrollBeyondLastLine: false, tabSize: 4, automaticLayout: true, ariaLabel: "Python code editor", wordWrap: "on", renderWhitespace: "boundary" }} />
  );
}
