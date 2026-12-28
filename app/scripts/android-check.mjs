// Checks on an Android device or emulator what no test of the page can: the Back button, that the work stays in memory,
// and the colours of clock and symbols. Used by the workflow after the application has been installed.
//
//   node android-check.mjs APPLICATION [folder for pictures]        ADB names the program adb, if it is not in PATH
//
// Everything is asked again until it holds or a long time is over, because an emulator can stand still for seconds. The
// page is used by its menu button and by keys, and what happened is seen by comparing pictures of the screen: the
// words of a web view, as `uiautomator` reports them, left out an open menu that was on the screen (web view 124).
import { execFileSync } from "node:child_process";
import { mkdirSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { deflateSync } from "node:zlib";

const pause = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

/** Keys for the page, in the words of browsers. The browser tests press the same ones on the same page. */
export const KEYS = {
  /** In the open menu of the project, whose first entry has the focus. */
  newProject: ["Enter"],
  undo: ["Control+z"],
  redo: ["Control+y"],
  /** From "As the system" to "Light", and from "Light" to "Dark". */
  nextMode: ["Control+,", "Tab", "Tab", "Tab", "Tab", "Tab", "ArrowRight"],
};
/**
 * The keys for formulas that write y=x, as row and column, and the size of the table at the lower end of the page with
 * the height of a row in CSS pixels. They are tapped, as people do: letters sent by adb count as a keyboard with a
 * cable, and Android then opens its own keyboard as well.
 */
export const TYPED = [[0, 1], [4, 4], [0, 0]];
export const TIMES = 8;
export const TABLE = { rows: 5, columns: 6, height: 52 };
/** Middle of the menu button of the project in CSS pixels, from the corner of the page. */
export const MENU = { x: 80, y: 24 };
/** Height of the head of the page with this button, in CSS pixels. */
export const HEAD = 48;
/** Shares of the page: a menu or a curve changes more than `SEEN`; what has returned differs by less than `SAME`. */
export const SEEN = 0.01;
export const SAME = 0.003;
const codes = { Enter: 66, Tab: 61, ArrowRight: 22, Control: 113, ",": 55, z: 54, y: 53 };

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

function formOf(screen) {
  const [width, height] = [screen.readUInt32LE(0), screen.readUInt32LE(4)];
  const head = screen.length - 4 * width * height;
  if (head < 12 || head > 64) throw new Error("The picture of the screen has another form than expected.");
  return { width, height, head };
}

/** Share of the pixels below row `top` that differ visibly between two pictures. */
export function difference(a, b, top = 0) {
  const { width, height, head } = formOf(a);
  const other = formOf(b);
  if (other.width !== width || other.height !== height) return 1;
  let [count, all] = [0, 0];
  for (let y = top; y < height; y += 2) {
    for (let x = y % 4 === 0 ? 0 : 1; x < width; x += 2) {
      const at = 4 * (y * width + x);
      all++;
      if ([0, 1, 2].some((k) => Math.abs(a[head + at + k] - b[other.head + at + k]) > 12)) count++;
    }
  }
  return count / all;
}

/** Brightness from 0 to 1 of a row of the picture of the screen, by the most frequent value. */
export function brightness(screen, y) {
  const { width, height, head } = formOf(screen);
  if (y >= height) throw new Error("The picture of the screen is too small.");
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
  const { width, height, head } = formOf(screen);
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

/** `call` runs adb with these words and returns what it wrote, or a promise of it. */
export async function check(application, call, { say = console.log, keep = () => {}, remember = () => {}, limit = 60_000, step = 1000, calm = 4000 } = {}) {
  /** The connection can be lost for a moment. A tap that may have arrived is not repeated. */
  const adb = async (words, tries = 4) => {
    try {
      return await call(words);
    } catch (error) {
      const never = /offline|no devices|device '.*' not found|closed/.test(`${error.message} ${error.stderr ?? ""}`);
      if (tries <= 1 || (words[1] === "input" && !never)) throw error;
      await pause(step);
      return adb(words, tries - 1);
    }
  };
  const shell = async (...words) => (await adb(["shell", ...words])).toString("utf8").replaceAll("\r", "");
  const quietly = (...words) => shell(...words).catch(() => "");
  /** Waits until `test` returns something other than false or null. A failing call counts as "not yet". */
  async function until(what, test) {
    const end = Date.now() + limit;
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
      if (!(await test())) throw new Error(what);
      await pause(step);
    } while (Date.now() < end);
  }

  const activities = () => shell("dumpsys", "activity", "activities");
  const inFront = async () => (await activities()).split("\n").some((l) => /ResumedActivity[:=]/.test(l) && l.includes(`${application}/`));
  /** Process and activity. They change if the application was ended, also if it looks the same afterwards. */
  const alive = async () => {
    const record = new RegExp(`ActivityRecord\\{(\\w+) u\\d+ ${application.replaceAll(".", "\\.")}/`).exec(await activities())?.[1];
    const process = (await quietly("pidof", application)).trim();
    return record && process ? `${record} in process ${process}` : null;
  };
  const back = () => shell("input", "keyevent", "4");
  const start = () => shell("am", "start", "-n", `${application}/.MainActivity`);
  const density = Number(/(\d+)\s*$/.exec((await shell("wm", "density")).trim())?.[1] ?? 420) / 160;
  /** Upper border of the page: below the status bar. */
  const top = async () => Number(/type=statusBars frame=\[\d+,\d+\]\[\d+,(\d+)\]/.exec(await shell("dumpsys", "window"))?.[1] ?? Math.round(48 * density));
  /** Lower border of the page: above the navigation bar. */
  const bottom = async () => Number(/type=navigationBars frame=\[\d+,(\d+)\]/.exec(await shell("dumpsys", "window"))?.[1] ?? formOf(await screen()).height - Math.round(24 * density));
  const screen = () => adb(["exec-out", "screencap"]);
  const typeFormula = async () => {
    const [low, { width }] = [await bottom(), formOf(await screen())];
    for (const [row, column] of TYPED) {
      const [x, y] = [((column + 0.5) * width) / TABLE.columns, low - (TABLE.rows - row - 0.5) * TABLE.height * density];
      await shell("input", "tap", String(Math.round(x)), String(Math.round(y)));
      await pause(step / 4);
    }
  };
  /** A picture that no longer changes. */
  const still = async (what) => {
    const from = await top();
    let last = await screen();
    return until(`a picture that stands still: ${what}`, async () => {
      const next = await screen();
      const moves = difference(last, next, from);
      last = next;
      return moves < SAME / 10 ? next : null;
    }).finally(() => remember(what, last));
  };
  const changed = async (what, before) => {
    const from = await top();
    await until(what, async () => difference(before, await screen(), from) > SEEN);
    return still(what);
  };
  /** The same page below its head. The head is compared by itself, see `headAs`. */
  const same = async (what, as) => {
    const from = (await top()) + Math.round(HEAD * density);
    let share = 1;
    await until(what, async () => (share = difference(as, await screen(), from)) < SAME).catch((error) => {
      throw new Error(`${error.message}: ${(100 * share).toFixed(2)} % of the picture differ`);
    });
  };
  /** A button may keep a colour for the pointer after a tap. That is no fault of Back, but it should be known. */
  const headAs = async (as) => {
    const [from, now] = [await top(), await screen()];
    const { width, height, head } = formOf(now);
    const end = head + 4 * width * (from + Math.round(HEAD * density));
    const cut = (all) => Buffer.concat([all.subarray(0, end), Buffer.alloc(4 * width * height + head - end)]);
    const share = difference(cut(as), cut(now), from);
    if (share > SAME) say(`::warning::The head of the page looks different after the menu was closed (${(100 * share).toFixed(2)} % of the page).`);
  };
  const keys = async (all) => {
    for (const key of all) {
      const parts = key.split("+").map((part) => String(codes[part]));
      await shell("input", parts.length > 1 ? "keycombination" : "keyevent", ...parts);
      await pause(step / 4);
    }
  };
  const openMenu = async () => shell("input", "tap", String(Math.round(MENU.x * density)), String((await top()) + Math.round(MENU.y * density)));
  const pageIsDark = async () => brightness(await screen(), (await top()) + Math.round(5 * density)) < 0.5;
  const barsFit = async (what, dark) => {
    await until(`${dark ? "a dark" : "a light"} page: ${what}`, async () => (await pageIsDark()) === dark);
    await until(`${dark ? "light" : "dark"} symbols: ${what}`, async () => {
      const symbols = wantsDarkSymbols(await shell("dumpsys", "window", "windows"), application);
      return symbols !== null && symbols.status === !dark && symbols.navigation === !dark;
    });
    say(`ok      ${what}: ${dark ? "dark page, light symbols" : "light page, dark symbols"}`);
  };
  const set = (table, name, value) => quietly("settings", "put", table, name, value);

  // A dialog about a slow part of the system would take the taps, and animations delay them.
  for (const [table, name, value] of [["global", "hide_error_dialogs", "1"], ["global", "window_animation_scale", "0"], ["global", "transition_animation_scale", "0"], ["global", "animator_duration_scale", "0"], ["system", "accelerometer_rotation", "0"], ["system", "user_rotation", "0"]]) await set(table, name, value);
  await quietly("wm", "dismiss-keyguard");
  await quietly("cmd", "uimode", "night", "no");
  // Not from the home screen: then the system would end the application with Back by itself.
  await start();
  await until("the application in front", inFront);

  const before = await until("the process", alive);
  const faults = [];
  /** A fault does not hide what comes after it. */
  const part = async (name, steps) => {
    try {
      if (!(await inFront())) await start();
      await until("the application in front", inFront);
      await steps();
    } catch (error) {
      faults.push(error.message);
      say(`FAILED  ${name}: ${error.message}`);
      await keep(`failed-${faults.length}`);
    }
  };

  let work = null;
  await part("Back with something open", async () => {
    // Some work, so that there is something to lose.
    const first = await still("the first page");
    await openMenu();
    const menu = await changed("the menu on the first page", first);
    await keep("menu");
    await keys(KEYS.newProject);
    await changed("the new project", menu);
    await typeFormula();
    await pause(2 * step);
    const typed = await still("the typed formula, with the keys for formulas");
    // The keyboard of the system would take the first Back for itself.
    const keyboard = /mInputShown=(\w+)/.exec(await quietly("dumpsys", "input_method"))?.[1];
    if (keyboard === "true") throw new Error("The keyboard of the system is open beside the keys for formulas.");
    await back();
    await stays("Back with the keys for formulas left the application", inFront);
    work = await changed("the keys for formulas to close after Back", typed);
    if (difference(first, work, await top()) < SEEN) throw new Error("The typed curve is not on the screen.");
    await keep("work");

    await openMenu();
    await changed("the menu over the work", work);
    await back();
    await stays("Back with an open menu left the application", inFront);
    await same("the closed menu", work);
    await headAs(work);
    say("ok      Back closes the menu, and the application stays in front");
  });
  await part("Back with nothing open", async () => {
    work ??= await still("the page");
    await back();
    await until("another application in front", async () => !(await inFront()));
    await stays("Back ended the application", async () => (await alive()) === before);
    await start();
    await until("the application in front again", inFront);
    const after = await until("the process", alive);
    if (after !== before) throw new Error(`The application was started anew: ${before}, then ${after}.`);
    await same("the work after the return", work);
    say(`ok      Back with nothing open puts the application into the background, and it returns with its work (${after})`);
    await keys(KEYS.undo);
    await changed("Undo after the return", work);
    await keys(KEYS.redo);
    await same("the work after Undo and Redo", work);
    say("ok      Undo and Redo still work after the return");
  });
  // Once Back left the application only now and then, so a single try says little.
  await part("Back with the settings, again and again", async () => {
    for (let i = 1; i <= TIMES; i++) {
      const before = await still("the page");
      await keys(["Control+,"]);
      await changed(`the settings, time ${i}`, before);
      await back();
      await pause(step);
      if (!(await inFront())) throw new Error(`Back with the settings left the application, time ${i} of ${TIMES}`);
      await until(`the closed settings, time ${i}`, async () => difference(before, await screen(), await top()) < SEEN);
    }
    say(`ok      Back closes the settings, ${TIMES} times out of ${TIMES}`);
  });
  await part("clock and symbols, as the system", async () => {
    await barsFit("light system", false);
    await keep("light");
    await shell("cmd", "uimode", "night", "yes");
    await barsFit("dark system", true);
    await keep("dark");
  });
  await part("clock and symbols, own choice", async () => {
    const nextMode = async () => {
      await keys(KEYS.nextMode);
      await pause(step);
      await back();
      await stays("Back with the settings left the application", inFront);
    };
    await nextMode();
    await barsFit("light application on a dark system", false);
    await keep("light-on-dark");
    await set("system", "user_rotation", "1");
    await pause(3 * step);
    await barsFit("the same after turning", false);
    await set("system", "user_rotation", "0");
    await pause(3 * step);
    await shell("cmd", "uimode", "night", "no");
    await nextMode();
    await barsFit("dark application on a light system", true);
    await keep("dark-on-light");
  });
  await part("the same process", async () => {
    const last = await until("the process", alive);
    if (last !== before) throw new Error(`The application was started anew after a change of the system: ${before}, then ${last}.`);
    say("ok      The same process and activity from the first check to the last");
  });
  if (faults.length > 0) throw new Error(faults.join("; "));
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
  const pictures = [];
  try {
    await check(application, adb, { keep, remember: (name, picture) => pictures.push([name, picture]) });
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
      const log = adb(["logcat", "-d"]).toString("utf8").split("\n").filter((l) => /Console|RustStdout|AndroidRuntime|chromium|CoreBackPreview|BackInvoked|BackDispatcher|BackNavigation|moveTaskToBack/i.test(l) && !/StrictMode|Cronet|glBindAttrib/.test(l));
      return [...version, ...log.slice(-120).map((l) => l.slice(0, 400))];
    });
    tell("Picture in grey: size, then deflate in base64", () => smallPicture(adb(["exec-out", "screencap"])));
    for (const [name, picture] of pictures.slice(-8)) tell(`Before, ${name}`, () => smallPicture(picture));
    process.exitCode = 1;
  }
}
