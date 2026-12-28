// Takes the permission for the network out of the generated Android project.
//
// `tauri android init` writes it for every application. The web view asks the application itself
// for the page, so this application does not need it. Run after `npm run tauri android init`.
import { readFileSync, writeFileSync } from "node:fs";

const path = new URL("../src-tauri/gen/android/app/src/main/AndroidManifest.xml", import.meta.url);
const manifest = readFileSync(path, "utf8");
const permission = /^\s*<uses-permission android:name="android\.permission\.INTERNET"\s*\/>\s*\n/m;
if (!permission.test(manifest)) throw new Error("The manifest no longer has the expected line. Check the template.");
writeFileSync(path, manifest.replace(permission, ""));
console.log("android.permission.INTERNET removed");
