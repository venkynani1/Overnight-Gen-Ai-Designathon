import { chromium } from "playwright";
const br = await chromium.launch({ channel: "chrome", args: ["--no-sandbox", "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", "--use-file-for-fake-video-capture=/tmp/bench/face.y4m"] });
const p = await br.newPage();
p.on("console", (m) => { if (m.type() === "error") console.error("console:", m.text()); });
await p.goto("http://127.0.0.1:8899/index.html");
await p.waitForFunction(() => window.result, null, { timeout: 180000 });
console.log(JSON.stringify(await p.evaluate(() => window.result)));
await br.close();
