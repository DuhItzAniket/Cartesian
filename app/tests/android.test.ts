// The changes to the generated Android project. The texts are those of the template of @tauri-apps/cli 2.13.1.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
// @ts-expect-error The script has no types.
import { changeActivity, changeManifest, rules } from "../scripts/android-prepare.mjs";

const file = (path: string) => readFileSync(new URL(`../${path}`, import.meta.url), "utf8");
const manifest = `<?xml version="1.0" encoding="utf-8"?>
<manifest xmlns:android="http://schemas.android.com/apk/res/android">
    <uses-permission android:name="android.permission.INTERNET" />

    <!-- AndroidTV support -->
    <uses-feature android:name="android.software.leanback" android:required="false" />

    <application
        android:icon="@mipmap/ic_launcher"
        android:label="@string/app_name"
        android:theme="@style/Theme.cartesian_app"
        android:usesCleartextTraffic="\${usesCleartextTraffic}">
        <activity
            android:configChanges="orientation|keyboardHidden|keyboard|screenSize|locale|smallestScreenSize|screenLayout|uiMode"
            android:launchMode="singleTask"
            android:name=".MainActivity"
            android:exported="true">
        </activity>
    </application>
</manifest>
`;
const activity = `package io.github.example.app

import android.os.Bundle
import androidx.activity.enableEdgeToEdge

class MainActivity : TauriActivity() {
  override fun onCreate(savedInstanceState: Bundle?) {
    enableEdgeToEdge()
    super.onCreate(savedInstanceState)
  }
}
`;

test("the manifest loses the network and gets the gesture for Back and room for the keyboard", () => {
  const changed: string = changeManifest(manifest);
  assert.ok(!changed.includes("android.permission.INTERNET"));
  assert.match(changed, /<application\n\s+android:enableOnBackInvokedCallback="true"\n/);
  assert.match(changed, /<activity\n\s+android:windowSoftInputMode="adjustResize"\n/);
  const added = /\n\s+android:(enableOnBackInvokedCallback|windowSoftInputMode)="\w+"/g;
  assert.equal(changed.replace(added, ""), manifest.replace('    <uses-permission android:name="android.permission.INTERNET" />\n\n', ""), "nothing else changes");
  assert.equal(changeManifest(manifest.replaceAll("\n", "\r\n")), changed, "the template as Windows writes it");
  assert.throws(() => changeManifest(changed), /has changed \(permission for the network\)/);
  assert.throws(() => changeManifest(manifest.replace("|uiMode", "")), /after turning/);
  assert.throws(() => changeManifest(manifest.replace("<activity", '<activity android:windowSoftInputMode="adjustPan"')), /itself/);
});

test("the activity gets our class, unless the template does more than it did", () => {
  const own = file("android/MainActivity.kt");
  const changed: string = changeActivity(activity, own);
  assert.match(changed, /^package io\.github\.example\.app\n/);
  assert.ok(!changed.includes("__PACKAGE__"));
  assert.equal(changeActivity(activity.replaceAll("\n", "\r\n"), own), changed, "the template as Windows writes it");
  assert.throws(() => changeActivity(activity.replace("enableEdgeToEdge()", "enableEdgeToEdge()\n    installSplashScreen()"), own), /MainActivity\.kt/);
  // The three places that name the function for the colours of the bars.
  assert.match(own, /fun showLook\(dark: Boolean, ground: Int\)/);
  assert.match(rules, /void showLook\(boolean, int\);/);
  assert.match(file("src-tauri/src/look.rs"), /"showLook",\s*"\(ZI\)V"/);
});

test("Back is taken from the start, by the function that the page offers", () => {
  const own = file("android/MainActivity.kt");
  assert.match(own, /super\.onCreate\(savedInstanceState\)[^]*addCallback\(this, object : OnBackPressedCallback\(true\)/);
  // The name on both sides. The browser tests call it as written in MainActivity.kt.
  assert.match(own, /evaluateJavascript\("window\.cartesianBack \? window\.cartesianBack\(\) : false"\) \{ closed -> if \(closed != "true"\) leave\(\) \}/);
  assert.match(file("src/system/for-app.ts"), /Object\.assign\(window, \{ cartesianBack: close \}\)/);
});
