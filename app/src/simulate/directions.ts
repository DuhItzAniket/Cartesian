// Arrows of direction: a grid that is fixed to the plane, so that the arrows move with it, and one request at a time.
import type { ArrowsRequest, Engine, System } from "../engine/types.ts";
import type { Size } from "../plot/view.ts";
import { viewOf, type RunCamera } from "./camera.ts";
import { SPACING, type Field } from "./paint.ts";

/** The engine takes 2 to 100 cells on each axis. */
const MOST = 100;

/** The cells of the grid that the view needs. */
function cells(low: number, high: number, width: number): { low: number; high: number; number: number } {
  const first = Math.floor(low / width);
  const number = Math.min(MOST, Math.max(2, Math.ceil(high / width) - first));
  return { low: first * width, high: (first + number) * width, number };
}

export function requestFor(system: System, text: string, parameters: Readonly<Record<string, number>>, of: { readonly across: number | null; readonly upwards: number }, camera: RunCamera, size: Size): ArrowsRequest {
  const { xMin, xMax, yMin, yMax } = viewOf(camera, size);
  const apart = Math.min(SPACING, Math.max(40, Math.min(size.width, size.height) / 8));
  const [x, y] = [cells(xMin, xMax, apart * camera.across), cells(yMin, yMax, apart * camera.upwards)];
  const view = { xMin: x.low, xMax: x.high, yMin: y.low, yMax: y.high };
  return { system: text, parameters, time: system.from, ...of, values: system.states.map(() => 0), view, columns: x.number, rows: y.number };
}

/** Of the requests that come while the engine works only the newest is kept. */
export class LatestField {
  readonly #engine: Engine;
  readonly #show: (field: Field | null) => void;
  #wanted = "";
  #next: ArrowsRequest | null = null;
  #busy = false;

  constructor(engine: Engine, show: (field: Field | null) => void) {
    this.#engine = engine;
    this.#show = show;
  }

  ask(request: ArrowsRequest | null): void {
    const key = JSON.stringify(request);
    if (key === this.#wanted) return;
    this.#wanted = key;
    this.#next = request;
    if (!request) this.#show(null);
    else void this.#work();
  }

  async #work(): Promise<void> {
    if (this.#busy) return;
    this.#busy = true;
    while (this.#next) {
      const request = this.#next;
      this.#next = null;
      // Directions are an addition. Whatever stops them stops the run as well, and the line says it there.
      const answer = await this.#engine.arrows(request).catch(() => null);
      if (this.#wanted === "null") continue;
      if (answer || !this.#next) this.#show(answer && { view: request.view, columns: request.columns, rows: request.rows, arrows: answer.arrows });
    }
    this.#busy = false;
  }
}
