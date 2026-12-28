// Icons for all systems from icon/icon.json, which `npm run logo` writes. The files for computers have a
// drawing of their own for every small size and replace the ones that `tauri icon` scales down.
import { spawnSync } from "node:child_process";
import { copyFileSync, readdirSync } from "node:fs";

const result = spawnSync("npx tauri icon icon/icon.json", { stdio: "inherit", shell: true });
if (result.status !== 0) process.exit(result.status ?? 1);
for (const name of readdirSync("icon/desktop")) copyFileSync(`icon/desktop/${name}`, `src-tauri/icons/${name}`);
