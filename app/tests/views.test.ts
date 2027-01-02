// What the page keeps for the pictures of runs and data, apart from what is drawn.
import assert from "node:assert/strict";
import test from "node:test";
import { restText } from "../src/claims.ts";
import type { Engine, RunRequest } from "../src/engine/types.ts";
import { readProject, writeProject } from "../src/project/format.ts";
import { changeParameter, newProject, type Project } from "../src/project/project.ts";
import { projectOfSystem, systemExamples } from "../src/simulate/examples.ts";
import { wasmEngine } from "./helpers.ts";

// The compiler of Svelte makes signals of these two words. Here a field is enough, because nothing waits for a change.
Object.assign(globalThis, { $state: Object.assign(<T>(v: T) => v, { raw: <T>(v: T) => v }) });
const { SimulationWork } = await import("../src/simulate/work.svelte.ts");

const example = (title: string) => projectOfSystem(systemExamples.find((e) => e.title === title)!);
const versions = { application: "1.2.3", engine: "0.1.0" };

function page(project: Project, engine: Engine = wasmEngine()) {
  const host = {
    engine,
    project,
    groups: [] as (string | null)[],
    said: [] as string[],
    announced: 0,
    change(next: Project, group: string | null = null) {
      host.project = next;
      host.groups.push(group);
      work.follow(true);
    },
    amend: (next: Project) => void (host.project = next),
    say: ({ text }: { text: string }) => void host.said.push(text),
    announce: () => void host.announced++,
  };
  const work = new SimulationWork(host);
  return { host, work };
}
/** The same engine with other answers for some questions. */
const altered = (engine: Engine, other: Partial<Engine>): Engine =>
  new Proxy(engine, {
    get(of, name) {
      const own = Reflect.get(other, name) ?? Reflect.get(of, name);
      return typeof own === "function" ? own.bind(of) : own;
    },
  });
async function until(test: () => boolean) {
  for (const start = Date.now(); !test(); ) {
    if (Date.now() - start > 10_000) throw new Error("waited in vain");
    await new Promise((resolve) => setTimeout(resolve, 5));
  }
}

test("a system of a project is read, run and compared, and the line says it", async () => {
  const { host, work } = page(example("Orbit"));
  assert.equal(work.line.claim, null);
  work.follow(true);
  await until(() => work.run?.part.done === true);
  assert.deepEqual([work.line.claim!.word, work.former, host.announced], ["Measured", null, 1]);
  assert.match(restText(work.line.claim!.rest), /^max \u0394 \d/);
  // Start values are letters with sliders, like the others.
  assert.deepEqual(work.letters.map((l) => l.parameter.name), ["x(0)", "x'(0)", "y(0)", "y'(0)"]);
  assert.deepEqual([...work.starts].sort(), ["x'(0)", "x(0)", "y'(0)", "y(0)"]);
  assert.equal(work.letters.find((l) => l.parameter.name === "y'(0)")!.parameter.value, 2);

  // Another value: the run before is a former one at once, and nothing is stated until the new one is there.
  const before = work.run!;
  host.change(changeParameter(host.project, "y'(0)", { value: 1.5 }));
  assert.deepEqual([work.run, work.former, work.line.claim], [null, before, null]);
  await until(() => work.run !== null);
  assert.equal(work.line.claim!.word, "Preview");
  await until(() => work.line.claim?.word === "Measured");
  assert.equal(host.announced, 1, "a slider is not read out");
  work.reset();
});

test("typing: an error waits for a pause, letters are one step, and without text there is no system", async () => {
  const { host, work } = page(newProject());
  work.follow(true);
  work.type(0, "x' =");
  await until(() => work.reading !== null);
  assert.ok(!work.reading!.ok);
  assert.equal(work.line.claim, null, "not while somebody types");
  work.typing = false;
  assert.deepEqual([work.line.claim!.word, work.line.claim!.sign], ["No result", "error"]);
  work.type(0, "x' = -x");
  work.type(1, "y' = x");
  assert.deepEqual([work.lines, host.groups], [["x' = -x", "y' = x"], ["system 0", "system 0", "system 1"]]);
  await until(() => work.line.claim?.word === "Measured");
  work.adjust({ end: 5 });
  await until(() => work.run?.part.done === true);
  assert.equal(work.run!.opened.end, 5);
  work.setLines(["", " "]);
  assert.deepEqual([host.project.system, work.run, work.line.claim], [null, null, null]);
  // A start that the system forbids is a fault in the words of the engine.
  host.change({ ...example("Throw"), parameters: [{ name: "y(0)", value: -1, min: -10, max: 10 }] });
  await until(() => work.line.claim !== null);
  assert.deepEqual([work.line.claim!.word, work.line.claim!.rest], ["No result", ["The condition does not hold at the start."]]);
  work.reset();
});

test("a run is saved with its project and goes on where it was", async () => {
  const first = page(example("Lorenz"));
  first.work.follow(true);
  await until(() => first.work.run?.part.done === true);
  const bytes = await first.work.save();
  assert.ok(bytes !== null && bytes.length > 1000);
  const text = writeProject(first.host.project, null, versions, bytes);
  const { project, run, notes } = readProject(text);
  assert.deepEqual([notes, run], [[], bytes]);

  const engine = wasmEngine();
  const calls: string[] = [];
  const watched = altered(engine, {
    openRun: (r: RunRequest) => (calls.push("open"), engine.openRun(r)),
    restoreRun: (b: Uint8Array<ArrayBuffer>, r: RunRequest) => (calls.push("restore"), engine.restoreRun(b, r)),
  });
  const second = page(project, watched);
  second.work.reset(run);
  second.work.follow(true);
  await until(() => second.work.run?.part.done === true);
  assert.deepEqual([calls, second.host.said], [["restore"], []]);
  assert.deepEqual(second.work.line.claim, first.work.line.claim);

  // Damaged bytes are no run. The same one is computed from its beginning, and the page says why.
  const third = page(project, watched);
  const wrong = bytes.slice();
  wrong[99] ^= 1;
  third.work.reset(wrong);
  third.work.follow(true);
  await until(() => third.work.run?.part.done === true);
  assert.deepEqual(calls.slice(1), ["restore", "open"]);
  assert.match(third.host.said.join(), /It is computed again\.$/);
  for (const { work } of [first, second, third]) work.reset();
});

test("a run that takes long can be stopped, also if a former one ends after the change, and when a slider rests", async () => {
  const engine = wasmEngine();
  let hold: Promise<void> | null = null;
  const slow = altered(engine, {
    continueRun: async (...a: Parameters<Engine["continueRun"]>) => {
      const answer = await engine.continueRun(...a);
      if (hold) await hold;
      // No answer of a long run comes at once.
      else await new Promise((resolve) => setTimeout(resolve, 20));
      return answer;
    },
  });
  const { host, work } = page(example("Orbit"), slow);
  let release = () => {};
  hold = new Promise((resolve) => (release = resolve));
  work.follow(true);
  await until(() => work.reading !== null);
  await new Promise((resolve) => setTimeout(resolve, 100));
  // The first run has answered, and the page does not know it yet.
  work.adjust({ longest: 0.00002 });
  hold = null;
  release();
  await until(() => work.line.work !== null && work.run !== null);
  assert.ok(work.line.work!.stop && !work.run!.part.done);
  work.halt();
  assert.equal(work.line.work, null);
  await new Promise((resolve) => setTimeout(resolve, 300));
  assert.equal(work.line.work, null, "an answer that was on its way does not say that something is computed");
  // The run of a slider is quick or not; the one that is compared follows by itself and can be stopped as well.
  host.change(changeParameter(host.project, "y'(0)", { value: 1.5 }));
  await until(() => work.run !== null && !work.run.moving && work.line.work !== null);
  assert.equal(work.run!.part.done, false);
  work.reset();
});

test("nothing is computed while another picture is open, and the run goes on afterwards", async () => {
  const engine = wasmEngine();
  let asked = 0;
  const slow = altered(engine, {
    continueRun: async (...a: Parameters<Engine["continueRun"]>) => {
      asked++;
      // Slow answers, so that the run does not end during the test.
      await new Promise((resolve) => setTimeout(resolve, 3));
      return { ...(await engine.continueRun(...a)), engineMilliseconds: 1e6 };
    },
  });
  const { host, work } = page({ ...example("Lorenz") }, slow);
  host.project = { ...host.project, system: { ...host.project.system!, longest: 0.0005 } };
  work.follow(false);
  await new Promise((resolve) => setTimeout(resolve, 20));
  assert.equal(asked, 0);
  work.follow(true);
  await until(() => asked >= 3);
  work.playing = true;
  work.follow(false);
  await new Promise((resolve) => setTimeout(resolve, 40));
  const rest = asked;
  await new Promise((resolve) => setTimeout(resolve, 40));
  assert.deepEqual([asked, work.playing], [rest, false]);
  work.follow(true);
  await until(() => asked > rest);
  // Halted by hand it waits for the button in the line.
  work.halt();
  assert.deepEqual([work.line.claim!.action?.label, work.line.work], ["Go on", null]);
  work.follow(true);
  const halted = asked;
  await new Promise((resolve) => setTimeout(resolve, 60));
  assert.ok(asked <= halted + 1);
  work.goOn();
  await until(() => asked > halted + 2);
  work.reset();
  assert.equal(work.run, null);
});
