/**
 * 单次 bundle + 复用单个 Headless Chromium 实例批量渲染多帧 Remotion 关键帧 PNG。
 * 供 social-pub render-video --stills 调用，避免循环拉起 CLI 子进程反复冷启动浏览器。
 */

import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { bundle } from "@remotion/bundler";
import { openBrowser, renderStill, selectComposition } from "@remotion/renderer";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const studioRoot = path.resolve(__dirname, "..");

async function main() {
  const manifestPath = process.argv[2];
  if (!manifestPath || !fs.existsSync(manifestPath)) {
    throw new Error(`缺少或找不到 stills 清单文件: ${manifestPath || ""}`);
  }
  const manifest = JSON.parse(fs.readFileSync(manifestPath, "utf-8"));
  const inputProps = JSON.parse(fs.readFileSync(manifest.propsPath, "utf-8"));
  const entryPoint = path.join(studioRoot, "src", "index.ts");

  const serveUrl = await bundle({
    entryPoint,
    publicDir: path.join(studioRoot, "public"),
  });

  const browser = await openBrowser("chrome");
  try {
    const composition = await selectComposition({
      serveUrl,
      id: manifest.composition,
      inputProps,
      puppeteerInstance: browser,
    });

    for (const item of manifest.targets || []) {
      fs.mkdirSync(path.dirname(item.output), { recursive: true });
      await renderStill({
        composition,
        serveUrl,
        output: item.output,
        frame: Number(item.frame) || 0,
        inputProps,
        puppeteerInstance: browser,
        imageFormat: "png",
      });
    }
  } finally {
    await browser.close({ silent: false });
    if (serveUrl && fs.existsSync(serveUrl)) {
      fs.rmSync(serveUrl, { recursive: true, force: true });
    }
  }
}

main().catch((err) => {
  console.error(err?.stack || String(err));
  process.exit(1);
});
