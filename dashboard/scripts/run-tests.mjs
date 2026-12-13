import { build } from "esbuild";
import { spawnSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const rootDir = path.resolve(__dirname, "..");
const outDir = path.join(rootDir, ".tmp-test-build");
const outFile = path.join(outDir, "workstation.integration.test.cjs");

fs.mkdirSync(outDir, { recursive: true });

try {
  await build({
    entryPoints: [path.join(rootDir, "tests", "workstation.integration.test.tsx")],
    outfile: outFile,
    bundle: true,
    platform: "node",
    format: "cjs",
    jsx: "automatic",
    target: ["node20"],
  });

  const res = spawnSync(process.execPath, ["--test", outFile], {
    stdio: "inherit",
    cwd: rootDir,
  });
  process.exitCode = res.status ?? 1;
} finally {
  fs.rmSync(outDir, { recursive: true, force: true });
}
