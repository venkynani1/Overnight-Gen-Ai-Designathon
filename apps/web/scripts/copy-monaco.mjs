// Serve the code editor from HexaIQ itself instead of a public CDN, so candidates' browsers make no third-party
// requests. Copies monaco-editor's prebuilt files into public/monaco before every build (not committed).
import { cpSync, existsSync, rmSync } from "node:fs";
const src = "node_modules/monaco-editor/min/vs", dst = "public/monaco/vs";
if (!existsSync(src)) { console.error("monaco-editor is not installed"); process.exit(1); }
rmSync("public/monaco", { recursive: true, force: true });
cpSync(src, dst, { recursive: true });
console.log("monaco copied to", dst);
