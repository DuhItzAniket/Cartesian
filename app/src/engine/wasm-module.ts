/** Calls of the WebAssembly module. Used by the worker and, without a browser, by the tests. */
interface Exports {
  memory: WebAssembly.Memory;
  input(length: number): number;
  output(): number;
  run(): number;
  begin(): void;
  advance(evaluations: number): number;
  progress(): number;
  version(): number;
}

export interface Answered {
  readonly answer: Uint8Array<ArrayBuffer>;
  /** Time in the module, without the pauses between two steps. */
  readonly milliseconds: number;
}

/** Evaluations of a formula in one step: a few milliseconds for ordinary formulas. */
const STEP = 200_000;

export class WasmModule {
  readonly version: string;
  readonly #exports: Exports;

  constructor(module: WebAssembly.Module) {
    // No imports: the module can compute and nothing else.
    this.#exports = new WebAssembly.Instance(module, {}).exports as unknown as Exports;
    this.version = new TextDecoder().decode(this.#answer(this.#exports.version()));
  }

  /** Answers a packed request. */
  run(request: Uint8Array): Answered {
    const start = performance.now();
    this.#write(request);
    const length = this.#exports.run();
    const milliseconds = performance.now() - start;
    return { answer: this.#answer(length), milliseconds };
  }

  /**
   * Answers a packed request in steps and yields the share that is done after each. Between two steps the caller may do
   * something else, or give the job up by starting another one.
   */
  *steps(request: Uint8Array, evaluations = STEP): Generator<number, Answered> {
    let start = performance.now();
    let milliseconds = 0;
    this.#write(request);
    this.#exports.begin();
    for (;;) {
      const length = this.#exports.advance(evaluations);
      if (length > 0) return { answer: this.#answer(length), milliseconds: milliseconds + performance.now() - start };
      milliseconds += performance.now() - start;
      yield this.#exports.progress();
      start = performance.now();
    }
  }

  /** Frees what a job that was given up has kept. */
  drop(): void {
    this.#write(new Uint8Array());
    this.#exports.begin();
  }

  #write(request: Uint8Array): void {
    const address = this.#exports.input(request.length);
    if (address === 0) throw new Error("The request is too long.");
    new Uint8Array(this.#exports.memory.buffer, address, request.length).set(request);
  }

  #answer(length: number): Uint8Array<ArrayBuffer> {
    const { memory, output } = this.#exports;
    return new Uint8Array(memory.buffer as ArrayBuffer, output(), length).slice();
  }
}
