// SPDX-License-Identifier: Apache-2.0
import { mkdir, writeFile } from "node:fs/promises";
import { basename } from "node:path";
import { build } from "esbuild";

const result = await build({
  entryPoints: ["web/app.tsx"],
  bundle: true,
  write: false,
  outdir: "dist/web/public",
  entryNames: "app",
  minify: true,
  platform: "browser",
  target: ["es2022"],
  jsx: "automatic",
  define: { "process.env.NODE_ENV": '"production"' },
});
const assets = Object.fromEntries(
  result.outputFiles.map((file) => [
    `/assets/${basename(file.path)}`,
    {
      contentType: file.path.endsWith(".css") ? "text/css; charset=utf-8" : "text/javascript; charset=utf-8",
      body: file.text,
    },
  ]),
);
await mkdir("dist/web", { recursive: true });
await writeFile("dist/web/assets.js", `export const dashboardAssets = ${JSON.stringify(assets)};\n`);
console.log("Built embedded dashboard assets");
