// Changes the Android project that `npm run tauri android init` has generated. Run after it.
//
// - The manifest: no permission for the network, which the template gives to every application; the web view asks the
//   application itself for the page. The gesture for Back of Android 13 and later. The window gives way to the keyboard.
// - `MainActivity.kt`: from app/android/MainActivity.kt, which says why.
// - A rule that keeps the function that the native part calls by its name.
//
// Every expected line of the template is checked, so that a new version of it is noticed and not half changed.
import { readFileSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

/** Replaces the only match, or tells which part of the template is another one. */
function change(text, from, to, what) {
  if (text.match(new RegExp(from.source, `${from.flags}g`))?.length !== 1) throw new Error(`The template for Android has changed (${what}). Check app/scripts/android-prepare.mjs.`);
  return text.replace(from, to);
}

export function changeManifest(manifest) {
  // On Windows the template has lines that end with a carriage return.
  let out = change(manifest.replaceAll("\r\n", "\n"), /^\s*<uses-permission android:name="android\.permission\.INTERNET"\s*\/>\s*\n/m, "", "permission for the network");
  if (/enableOnBackInvokedCallback|windowSoftInputMode/.test(out)) throw new Error("The template for Android now sets the gesture for Back or the keyboard itself. Check app/scripts/android-prepare.mjs.");
  out = change(out, /<application\n/, '<application\n        android:enableOnBackInvokedCallback="true"\n', "application");
  // Otherwise a turned phone would load the page again and lose the steps for Undo.
  if (!/android:configChanges="[^"]*orientation[^"]*uiMode[^"]*"/.test(out)) throw new Error("The template for Android starts the activity again after turning.");
  return change(out, /<activity\n/, '<activity\n            android:windowSoftInputMode="adjustResize"\n', "activity");
}

/** The class of the template does nothing but switch the drawing below the bars on. If it does more, that must not get lost. */
export function changeActivity(generated, own) {
  const bare = generated.replace(/\s+/g, " ");
  const known = /^package (\S+) import android\.os\.Bundle import androidx\.activity\.enableEdgeToEdge class MainActivity : TauriActivity\(\) \{ override fun onCreate\(savedInstanceState: Bundle\?\) \{ enableEdgeToEdge\(\) super\.onCreate\(savedInstanceState\) \} \} ?$/;
  const [, name] = known.exec(bare) ?? [];
  if (!name) throw new Error("The template for Android has changed (MainActivity.kt). Check app/android/MainActivity.kt.");
  return change(own, /__PACKAGE__/, name, "package");
}

export const rules = `# src-tauri/src/look.rs calls these functions by their names.
-keepclassmembers class **.MainActivity {
  public void showLook(boolean, int);
  public void leave();
}
`;

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const app = new URL("../src-tauri/gen/android/app/", import.meta.url);
  const { identifier } = JSON.parse(readFileSync(new URL("../src-tauri/tauri.conf.json", import.meta.url), "utf8"));
  const manifest = new URL("src/main/AndroidManifest.xml", app);
  const activity = new URL(`src/main/java/${identifier.replaceAll(".", "/")}/MainActivity.kt`, app);
  const own = readFileSync(new URL("../android/MainActivity.kt", import.meta.url), "utf8");
  // Both are made before the first is written.
  const [newManifest, newActivity] = [changeManifest(readFileSync(manifest, "utf8")), changeActivity(readFileSync(activity, "utf8"), own)];
  writeFileSync(manifest, newManifest);
  writeFileSync(activity, newActivity);
  // The template takes every file with this ending.
  writeFileSync(new URL("proguard-look.pro", app), rules);
  console.log("AndroidManifest.xml, MainActivity.kt and proguard-look.pro written");
}
