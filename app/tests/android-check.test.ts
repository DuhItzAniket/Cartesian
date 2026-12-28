// The check of the emulator, against a phone that is played here: it must pass on a right one and find every fault.
import assert from "node:assert/strict";
import test from "node:test";
import { inflateSync } from "node:zlib";
// @ts-expect-error The script has no types.
import { brightness, check, readNodes, smallPicture, wantsDarkSymbols } from "../scripts/android-check.mjs";

const APP = "io.github.example.app";
type Fault = "ends with Back" | "menu ignores Back" | "symbols follow the system" | "no words" | "starts again after turning" | "slow" | "never in front";

/** Answers of adb, in the form of Android 15. */
function phone(...faults: Fault[]) {
  const has = (f: Fault) => faults.includes(f);
  const s = { front: false, record: 0, open: [] as string[], night: false, mode: "As the system", undo: false, turned: false, calls: 0 };
  const dark = () => (s.mode === "As the system" ? s.night : s.mode === "Dark");
  const inMenu = () => s.open.at(-1);
  const names = () => {
    const page = [["Project Untitled, not saved", 200, 190], ["Undo", 900, 190], ["More", 1020, 190], ["x", 100, 1500], ["equals", 300, 1500], ["7", 500, 1500], ["Done", 700, 1500]];
    if (inMenu() === "project") page.push(["New project", 200, 300]);
    if (inMenu() === "more") page.push(["Settings", 900, 400]);
    if (inMenu() === "settings") return [["Close", 1000, 200], ["As the system", 200, 600], ["Light", 400, 600], ["Dark", 600, 600]];
    return page;
  };
  const tap = (x: number, y: number) => {
    const [name] = names().find((n) => n[1] === x && n[2] === y) ?? ["nothing"];
    if (name === "Project Untitled, not saved" || name === "nothing") s.open.push("project");
    else if (name === "More") s.open.push("more");
    else if (name === "Settings") s.open = ["settings"];
    else if (name === "New project") s.open.pop();
    else if (["Light", "Dark", "As the system"].includes(name as string)) s.mode = name as string;
    else if (name === "Done") s.undo = true;
  };
  const answer = (words: string[]): string | Buffer => {
    s.calls++;
    if (has("slow") && s.calls % 3 === 0) throw new Error("error: device offline");
    const [first, ...rest] = words[0] === "shell" ? words.slice(1) : words;
    const all = [first, ...rest].join(" ");
    if (all.startsWith("am start")) {
      if (s.record === 0) [s.record, s.undo, s.open] = [Math.floor(s.calls + 1000), false, []];
      s.front = !has("never in front");
      return "Starting: Intent";
    }
    if (all === "dumpsys activity activities") {
      const record = s.record ? `  * Hist  #0: ActivityRecord{${s.record.toString(16)} u0 ${APP}/.MainActivity t9}\n` : "";
      return `${record}  topResumedActivity=ActivityRecord{${(s.front ? s.record : 77).toString(16)} u0 ${s.front ? `${APP}/.MainActivity` : "com.android.launcher/.Home"} t9}\n`;
    }
    if (first === "pidof") return s.record ? "4242\n" : "";
    if (all === "input keyevent 4") {
      if (s.open.length > 0 && !has("menu ignores Back")) s.open.pop();
      else {
        s.front = false;
        if (has("ends with Back")) s.record = 0;
      }
      return "";
    }
    if (all.startsWith("input tap")) return tap(Number(rest[1]), Number(rest[2])), "";
    if (first === "uiautomator") {
      if (has("slow") && s.calls % 2 === 0) throw new Error("ERROR: could not get idle state.");
      return "UI hierchary dumped to: /sdcard/window.xml\n";
    }
    if (first === "cat") {
      const shown = has("no words") || !s.front ? [] : names();
      return `<?xml version='1.0'?><hierarchy rotation="0">${shown.map(([n, x, y]) => `<node index="0" text="" content-desc="${n}" enabled="${n !== "Undo" || s.undo}" bounds="[${Number(x) - 20},${Number(y) - 20}][${Number(x) + 20},${Number(y) + 20}]" />`).join("")}</hierarchy>`;
    }
    if (all === "wm density") return "Physical density: 420\n";
    if (all === "dumpsys window") return "  InsetsSource id=3 type=statusBars frame=[0,0][1080,128] visible=true\n";
    if (all === "dumpsys window windows") {
      const light = has("symbols follow the system") ? !s.night : !dark();
      return `  Window #3 Window{1f u0 StatusBar}:\n    mAttrs={ty=STATUS_BAR\n      apr=LIGHT_STATUS_BARS\n  Window #7 Window{4f u0 ${APP}/${APP}.MainActivity}:\n    mDisplayId=0\n    mAttrs={(0,0)(fillxfill) ty=BASE_APPLICATION\n${light ? "      apr=LIGHT_STATUS_BARS LIGHT_NAVIGATION_BARS\n" : ""}      bhv=DEFAULT}\n  Window #8 Window{5 u0 Wallpaper}:\n`;
    }
    if (all === "exec-out screencap") {
      const [w, h] = [40, 200];
      const out = Buffer.alloc(16 + 4 * w * h, dark() ? 30 : 240);
      out.writeUInt32LE(w, 0);
      out.writeUInt32LE(h, 4);
      return out;
    }
    if (all.startsWith("cmd uimode night")) s.night = rest.at(-1) === "yes";
    if (all.startsWith("settings put system user_rotation")) {
      if (s.turned !== (rest.at(-1) === "1") && has("starts again after turning")) s.record++;
      s.turned = rest.at(-1) === "1";
    }
    return "";
  };
  return (words: string[]) => Buffer.from(answer(words));
}

const run = async (...faults: Fault[]) => {
  const said: string[] = [];
  await check(APP, phone(...faults), { say: (line: string) => said.push(line), limit: 60, step: 0, calm: 4 });
  return said;
};

test("a right phone passes, also a slow one", async () => {
  const said = await run();
  assert.equal(said.filter((l) => l.startsWith("ok")).length, 8, said.join("\n"));
  assert.ok(!said.some((l) => l.includes("warning")));
  assert.equal((await run("slow")).filter((l) => l.startsWith("ok")).length, 8);
});

test("without the words of the page, what needs none is still checked", async () => {
  const said = await run("no words");
  assert.ok(said.some((l) => l.startsWith("::warning::")));
  assert.equal(said.filter((l) => l.startsWith("ok")).length, 5, said.join("\n"));
  await assert.rejects(run("no words", "ends with Back"), /Back ended the application/);
});

test("every fault of the second test on a phone is found", async () => {
  await assert.rejects(run("menu ignores Back"), /Back with an open menu left the application/);
  await assert.rejects(run("ends with Back"), /Back ended the application/);
  await assert.rejects(run("symbols follow the system"), /symbols: light application on a dark system/);
  await assert.rejects(run("starts again after turning"), /started anew after a change/);
  await assert.rejects(run("never in front"), /the application in front/);
});

test("answers of Android are read", () => {
  const nodes = readNodes(`<hierarchy><node text="a &amp; &#8722;" content-desc="" enabled="false" bounds="[0,10][20,30]" /><node text="" content-desc="" bounds="[0,0][9,9]"/><node text="gone" bounds="[0,0][0,0]"/></hierarchy>`);
  assert.deepEqual(nodes, [{ names: ["a & \u2212"], x: 10, y: 20, enabled: false }]);
  assert.equal(wantsDarkSymbols("  Window #1 Window{1 u0 other/x}:\n apr=LIGHT_STATUS_BARS", APP), null);
  assert.throws(() => brightness(Buffer.alloc(40), 0), /another form/);
});

test("the picture in the log can be read again", () => {
  const [width, height] = [7, 6];
  const screen = Buffer.alloc(16 + 4 * width * height, 255);
  screen.writeUInt32LE(width, 0);
  screen.writeUInt32LE(height, 4);
  screen.fill(0, 16, 16 + 4 * width * 3);
  const [size, ...text] = smallPicture(screen) as string[];
  assert.equal(size, "2 x 2");
  assert.deepEqual([...inflateSync(Buffer.from(text.join(""), "base64"))], [0, 0, 240, 240]);
});
