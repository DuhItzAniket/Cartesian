// Icons for all systems from icon/icon.json. The desktop files with small sizes are drawn by hand (larger dot, no
// tiles) and replace the ones that `tauri icon` scales down.
import { spawnSync } from "node:child_process";
import { copyFileSync, readdirSync } from "node:fs";

const result = spawnSync("npx tauri icon icon/icon.json", { stdio: "inherit", shell: true });
if (result.status !== 0) process.exit(result.status ?? 1);
for (const name of readdirSync("icon/desktop")) copyFileSync(`icon/desktop/${name}`, `src-tauri/icons/${name}`);
