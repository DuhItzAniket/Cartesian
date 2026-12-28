// Checks on an Android device or emulator what no test of the page can: the Back button, that the work stays in memory,
// and the colours of clock and symbols. Used by the workflow after the application has been installed.
//
//   node android-check.mjs APPLICATION [folder for pictures]        ADB names the program adb, if it is not in PATH
//
// Everything is asked again until it holds or a long time is over, because an emulator can stand still for seconds. The
// words of the page come from `uiautomator`, which sees a web view only after a while and not on every device. Without
// them the checks that need no words still run, and a warning says what was left out.
import { execFileSync } from "node:child_process";
import { mkdirSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { deflateSync } from "node:zlib";

const pause = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

/** Parts of the page and of the system: name, middle in pixels, and whether they can be used. */
export function readNodes(xml) {
  const plain = (text) => text.replace(/&#(\d+);/g, (_, n) => String.fromCodePoint(n)).replace(/&(quot|apos|lt|gt|amp);/g, (_, n) => ({ quot: '"', apos: "'", lt: "<", gt: ">", amp: "&" })[n]);
  return [...xml.matchAll(/<node [^>]*>/g)].flatMap(([node]) => {
    const value = (name) => plain(new RegExp(` ${name}="([^"]*)"`).exec(node)?.[1] ?? "");
    const [l, t, r, b] = value("bounds").match(/-?\d+/g)?.map(Number) ?? [];
    const names = [value("text"), value("content-desc")].filter(Boolean);
    return names.length > 0 && r > l && b > t ? [{ names, x: Math.round((l + r) / 2), y: Math.round((t + b) / 2), enabled: value("enabled") === "true" }] : [];
  });
}

/** Whether the window of the application asks for dark symbols, as they are needed on a light page. */
export function wantsDarkSymbols(windows, application) {
  const block = windows.split(/^\s*Window #\d+ /m).find((b) => b.startsWith("Window{") && b.split("\n", 1)[0].includes(`${application}/`));
  if (!block) return null;
  const flags = /^\s*apr=(.*)$/m.exec(block)?.[1] ?? "";
  return { status: flags.includes("LIGHT_STATUS_BARS"), navigation: /(?:^|[^_])LIGHT_NAVIGATION_BARS/.test(flags) };
}

/** Brightness from 0 to 1 of a row of the picture of the screen, by the most frequent value. */
export function brightness(screen, y) {
  const [width, height] = [screen.readUInt32LE(0), screen.readUInt32LE(4)];
  const head = screen.length - 4 * width * height;
  if (head < 12 || head > 64 || y >= height) throw new Error("The picture of the screen has another form than expected.");
  const counts = new Map();
  for (let x = 0; x < width; x++) {
    const at = head + 4 * (y * width + x);
    const value = Math.round(0.2126 * screen[at] + 0.7152 * screen[at + 1] + 0.0722 * screen[at + 2]);
    counts.set(value, (counts.get(value) ?? 0) + 1);
  }
  return [...counts].sort((a, b) => b[1] - a[1])[0][0] / 255;
}

/** The picture of the screen in grey and at a third of its size, as text for a log: width, height, compressed bytes. */
export function smallPicture(screen, by = 3) {
  const [width, height] = [screen.readUInt32LE(0), screen.readUInt32LE(4)];
  const head = screen.length - 4 * width * height;
  if (head < 12 || head > 64) throw new Error("The picture of the screen has another form than expected.");
  const [w, h] = [Math.floor(width / by), Math.floor(height / by)];
  const grey = Buffer.alloc(w * h);
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      let sum = 0;
      for (let i = 0; i < by * by; i++) {
        const at = head + 4 * ((y * by + Math.floor(i / by)) * width + x * by + (i % by));
        sum += 0.2126 * screen[at] + 0.7152 * screen[at + 1] + 0.0722 * screen[at + 2];
      }
      grey[y * w + x] = Math.round(sum / (by * by)) & 0xf0;
    }
  }
  return [`${w} x ${h}`, ...deflateSync(grey, { level: 9 }).toString("base64").match(/.{1,1000}/g)];
}

export async function check(application, call, { say = console.log, keep = () => {}, limit = 60_000, step = 1000, calm = 4000 } = {}) {
  /** The connection can be lost for a moment. A tap that may have arrived is not repeated. */
  const adb = (words, tries = 4) => {
    try {
      return call(words);
    } catch (error) {
      const never = /offline|no devices|device '.*' not found|closed/.test(`${error.message} ${error.stderr ?? ""}`);
      if (tries <= 1 || (words[1] === "input" && !never)) throw error;
      Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, step);
      return adb(words, tries - 1);
    }
  };
  const shell = (...words) => adb(["shell", ...words]).toString("utf8").replaceAll("\r", "");
  const quietly = (...words) => {
    try {
      return shell(...words);
    } catch {
      return "";
    }
  };
  /** Waits until `test` returns something other than false or null. A failing call counts as "not yet". */
  async function until(what, test, time = limit) {
    const end = Date.now() + time;
    let last = "";
    for (;;) {
      try {
        const value = await test();
        if (value !== false && value !== null && value !== undefined) return value;
      } catch (error) {
        last = ` (${error.message.split("\n")[0]})`;
      }
      if (Date.now() > end) throw new Error(`waited in vain for ${what}${last}`);
      await pause(step);
    }
  }
  /** Something must hold for a while and not only at once. */
  async function stays(what, test) {
    const end = Date.now() + calm;
    do {
      if (!test()) throw new Error(what);
      await pause(step);
    } while (Date.now() < end);
  }

  const activities = () => shell("dumpsys", "activity", "activities");
  const inFront = () => activities().split("\n").some((l) => /ResumedActivity[:=]/.test(l) && l.includes(`${application}/`));
  /** Process and activity. They change if the application was ended, also if it looks the same afterwards. */
  const alive = () => {
    const record = new RegExp(`ActivityRecord\\{(\\w+) u\\d+ ${application.replaceAll(".", "\\.")}/`).exec(activities())?.[1];
    const process = quietly("pidof", application).trim();
    return record && process ? `${record} in process ${process}` : null;
  };
  const back = () => shell("input", "keyevent", "4");
  const start = () => shell("am", "start", "-n", `${application}/.MainActivity`);
  const nodes = () => {
    // The file of a former call would otherwise count as an answer.
    shell("rm", "-f", "/sdcard/window.xml");
    shell("uiautomator", "dump", "/sdcard/window.xml");
    return readNodes(shell("cat", "/sdcard/window.xml"));
  };
  const find = (name) => nodes().find((n) => n.names.some((t) => name.test(t))) ?? null;
  const press = async (name) => {
    const { names, x, y } = await until(`the button ${name}`, () => find(name));
    say(`        tap on "${names[0]}" at ${x}, ${y}`);
    shell("input", "tap", String(x), String(y));
  };
  const density = Number(/(\d+)\s*$/.exec(shell("wm", "density").trim())?.[1] ?? 420) / 160;
  /** Upper border of the page: below the status bar. */
  const top = () => Number(/type=statusBars frame=\[\d+,\d+\]\[\d+,(\d+)\]/.exec(shell("dumpsys", "window"))?.[1] ?? Math.round(48 * density));
  const pageIsDark = () => brightness(adb(["exec-out", "screencap"]), top() + Math.round(5 * density)) < 0.5;
  const barsFit = async (what, dark) => {
    await until(`${dark ? "a dark" : "a light"} page: ${what}`, () => pageIsDark() === dark);
    await until(`${dark ? "light" : "dark"} symbols: ${what}`, () => {
      const symbols = wantsDarkSymbols(shell("dumpsys", "window", "windows"), application);
      return symbols !== null && symbols.status === !dark && symbols.navigation === !dark;
    });
    say(`ok      ${what}: ${dark ? "dark page, light symbols" : "light page, dark symbols"}`);
  };

  // A dialog about a slow part of the system would take the taps, and animations delay them.
  for (const [table, name, value] of [["global", "hide_error_dialogs", "1"], ["global", "window_animation_scale", "0"], ["global", "transition_animation_scale", "0"], ["global", "animator_duration_scale", "0"], ["system", "accelerometer_rotation", "0"], ["system", "user_rotation", "0"]]) quietly("settings", "put", table, name, value);
  quietly("wm", "dismiss-keyguard");
  quietly("cmd", "uimode", "night", "no");
  // Not from the home screen: then the system would end the application with Back by itself.
  start();
  await until("the application in front", inFront);

  const words = await until("the words of the page", () => find(/^Project /) !== null || null, 1.5 * limit).catch(() => false);
  if (words) {
    // Some work, so that there is something to lose.
    await press(/^Project /);
    await press(/^New project$/);
    for (const key of [/^x$/, /^equals$/, /^7$/, /^Done$/]) await press(key);
    await until("a change that can be undone", () => find(/^Undo$/)?.enabled || null);
  } else say("::warning::The words of the page could not be read. Settings, Undo and the closed menu were not checked.");

  if (words) {
    await press(/^Project /);
    await until("the open menu", () => find(/^New project$/));
  } else shell("input", "tap", String(Math.round(80 * density)), String(top() + Math.round(24 * density)));
  await pause(2 * step);
  keep("menu");
  back();
  await stays("Back with an open menu left the application", inFront);
  if (words) await until("the closed menu", () => find(/^New project$/) === null);
  say("ok      Back closes the menu, and the application stays in front");

  const before = await until("the process", alive);
  back();
  await until("another application in front", () => !inFront());
  await stays("Back ended the application", () => alive() === before);
  start();
  await until("the application in front again", inFront);
  const after = await until("the process", alive);
  if (after !== before) throw new Error(`The application was started anew: ${before}, then ${after}.`);
  if (words) await until("Undo after the return", () => find(/^Undo$/)?.enabled || null);
  say(`ok      Back with nothing open puts the application into the background, and it returns with its work (${after})`);

  await barsFit("light system", false);
  keep("light");
  shell("cmd", "uimode", "night", "yes");
  await barsFit("dark system", true);
  keep("dark");
  if (words) {
    const choose = async (name) => {
      await press(/^More$/);
      await press(/^Settings$/);
      await press(name);
      await until("the setting", () => find(/^As the system$/));
      back();
      await until("the closed settings", () => find(/^As the system$/) === null);
    };
    await choose(/^Light$/);
    await barsFit("light application on a dark system", false);
    keep("light-on-dark");
    shell("settings", "put", "system", "user_rotation", "1");
    await pause(3 * step);
    await barsFit("the same after turning", false);
    shell("settings", "put", "system", "user_rotation", "0");
    await pause(3 * step);
    shell("cmd", "uimode", "night", "no");
    await choose(/^Dark$/);
    await barsFit("dark application on a light system", true);
    keep("dark-on-light");
  }
  const last = await until("the process", alive);
  if (last !== before) throw new Error(`The application was started anew after a change of the system: ${before}, then ${last}.`);
  say("ok      The same process and activity from the first check to the last");
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const [application, folder] = process.argv.slice(2);
  if (!application) throw new Error("Which application?");
  if (folder) mkdirSync(folder, { recursive: true });
  const adb = (words) => execFileSync(process.env.ADB || "adb", words, { timeout: 90_000, maxBuffer: 2 ** 28, stdio: ["ignore", "pipe", "pipe"] });
  const keep = (name) => {
    if (!folder) return;
    try {
      writeFileSync(join(folder, `check-${name}.png`), adb(["exec-out", "screencap", "-p"]));
    } catch (error) {
      console.log(`::warning::No picture "${name}": ${error.message.split("\n")[0]}`);
    }
  };
  try {
    await check(application, adb, { keep });
  } catch (error) {
    keep("failed");
    console.log(`::error::${error.message}`);
    // What was there, in the log itself, because not everybody who reads it can fetch the pictures.
    const tell = (title, lines) => {
      console.log(`::group::${title}`);
      try {
        console.log(lines().join("\n"));
      } catch (reason) {
        console.log(`not available: ${reason.message.split("\n")[0]}`);
      }
      console.log("::endgroup::");
    };
    tell("Words on the screen", () => {
      adb(["shell", "uiautomator", "dump", "/sdcard/window.xml"]);
      return readNodes(adb(["shell", "cat", "/sdcard/window.xml"]).toString("utf8")).map((n) => `${n.x}, ${n.y}${n.enabled ? "" : ", disabled"}: ${n.names.join(" | ")}`);
    });
    tell("Web view and messages of the page", () => {
      const version = adb(["shell", "dumpsys", "webviewupdate"]).toString("utf8").split("\n").filter((l) => /Current WebView/.test(l));
      const log = adb(["logcat", "-d"]).toString("utf8").split("\n").filter((l) => /Console|RustStdout|AndroidRuntime|chromium/i.test(l));
      return [...version, ...log.slice(-40).map((l) => l.slice(0, 400))];
    });
    tell("Picture in grey: size, then deflate in base64", () => smallPicture(adb(["exec-out", "screencap"])));
    process.exitCode = 1;
  }
}
