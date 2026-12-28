import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { svelte } from "@sveltejs/vite-plugin-svelte";
import { defineConfig, type Plugin } from "vite";

/**
 * Policy of the web version. The application gets its policy from src-tauri/tauri.conf.json.
 * `wasm-unsafe-eval` permits compiling WebAssembly and nothing else.
 */
const webPolicy = [
  "default-src 'none'",
  "script-src 'self' 'wasm-unsafe-eval'",
  "worker-src 'self'",
  "connect-src 'self'",
  "style-src 'self'",
  "img-src 'self'",
  "font-src 'self'",
  "base-uri 'none'",
  "form-action 'none'",
].join("; ");

const addPolicy: Plugin = {
  name: "content-security-policy",
  apply: "build",
  transformIndexHtml: () => [
    { tag: "meta", attrs: { "http-equiv": "Content-Security-Policy", content: webPolicy }, injectTo: "head-prepend" },
  ],
};

export default defineConfig(({ mode }) => {
  const target = mode === "app" ? "app" : "web";
  const here = (path: string) => fileURLToPath(new URL(path, import.meta.url));
  const { version } = JSON.parse(readFileSync(here("./package.json"), "utf8"));
  return {
    define: { __APP_VERSION__: JSON.stringify(version) },
    // Relative addresses, so that the web version also works in a subfolder.
    base: "./",
    plugins: [svelte(), ...(target === "web" ? [addPolicy] : [])],
    // The application contains no WebAssembly, and the web version no call of native commands.
    resolve: {
      alias: { "#engine": here(`./src/engine/for-${target}.ts`), "#files": here(`./src/files/for-${target}.ts`), "#system": here(`./src/system/for-${target}.ts`) },
    },
    worker: { format: "es" },
    build: {
      outDir: `dist/${target}`,
      emptyOutDir: true,
      target: ["chrome109", "safari16", "firefox113"],
      assetsInlineLimit: 0,
      modulePreload: { polyfill: false },
    },
    server: { port: 1420, strictPort: true, host: process.env.TAURI_DEV_HOST || "localhost" },
    preview: { port: 1421, strictPort: true },
  };
});
