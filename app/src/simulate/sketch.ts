// The small pictures of the examples. They come from the engine like every other path.
import type { Engine, System } from "../engine/types.ts";
import { parameterOf } from "../project/project.ts";
import { cameraOn, rangeOf } from "./camera.ts";
import { axesOf } from "./columns.ts";
import { projectOfSystem, type SystemExample } from "./examples.ts";
import { requestOf } from "./system.ts";

export interface Sketch {
  readonly points: readonly (readonly [number, number])[];
  readonly x: readonly [number, number];
  readonly y: readonly [number, number];
  readonly equal: boolean;
}
const made = new Map<string, Sketch>();

let queue: Promise<unknown> = Promise.resolve();

/** One after the other: the engine keeps few runs open, and the one of the project is among them. */
export function sketch(engine: Engine, example: SystemExample): Promise<Sketch> {
  const next = queue.then(() => made.get(example.title) ?? compute(engine, example));
  queue = next.catch(() => {});
  return next;
}

async function compute(engine: Engine, example: SystemExample): Promise<Sketch> {
  const project = projectOfSystem(example);
  const entry = project.system!;
  const system = (await engine.readSystem(entry.lines.join("\n"))) as System;
  const values = Object.fromEntries(system.parameters.map((n) => [n, parameterOf(project, n).value]));
  const { run } = await engine.openRun({ ...requestOf(entry, values), rows: Math.min(entry.rows, 3000), compare: false });
  try {
    const { across, upwards: [up], equal } = axesOf(system, null, null);
    const points: [number, number][] = [];
    for (;;) {
      const part = await engine.continueRun(run, points.length, 2000);
      for (let r = 0; r < part.rows.length; r += part.width) points.push([part.rows[r + across.index], part.rows[r + up.index]]);
      if (!part.done || points.length < part.rowsComputed) continue;
      const path = { rows: part.rows, count: part.rows.length / part.width, width: part.width };
      const result = { points, x: rangeOf(part, path, across.index)!, y: rangeOf(part, path, up.index)!, equal };
      made.set(example.title, result);
      return result;
    }
  } finally {
    await engine.closeRun(run).catch(() => {});
  }
}

/** The colours are those of the axes, the path and the ground. */
export function drawSketch(canvas: HTMLCanvasElement, { points, x, y, equal }: Sketch, side: number, axis: string, curve: string, paper: string): void {
  const ratio = Math.min(devicePixelRatio, 2);
  canvas.width = canvas.height = Math.round(side * ratio);
  const g = canvas.getContext("2d")!;
  const camera = cameraOn(x, y, { width: 1000, height: 1000 }, equal);
  const scale = side / 1000;
  const [left, top] = [500 - camera.x / camera.across, 500 + camera.y / camera.upwards];
  g.scale(ratio, ratio);
  g.fillStyle = paper;
  g.fillRect(0, 0, side, side);
  g.fillStyle = axis;
  g.fillRect(left * scale - 0.5, 0, 1, side);
  g.fillRect(0, top * scale - 0.5, side, 1);
  g.strokeStyle = curve;
  g.lineWidth = 1.25;
  g.lineJoin = "round";
  g.beginPath();
  for (const [px, py] of points) g.lineTo((left + px / camera.across) * scale, (top - py / camera.upwards) * scale);
  g.stroke();
}
