export const LANGS: Record<string, { label: string; file: string; monaco: string }> = {
  python: { label: "Python", file: "solution.py", monaco: "python" },
  javascript: { label: "JavaScript (Node.js)", file: "solution.js", monaco: "javascript" },
  java: { label: "Java 21", file: "Solution.java", monaco: "java" },
  cpp: { label: "C++17", file: "solution.cpp", monaco: "cpp" },
  c: { label: "C (C17)", file: "solution.c", monaco: "c" },
  csharp: { label: "C# (.NET 8)", file: "Solution.cs", monaco: "csharp" },
  go: { label: "Go", file: "solution.go", monaco: "go" },
};
export const langLabel = (l?: string) => (l && LANGS[l]?.label) || l || "Python";
