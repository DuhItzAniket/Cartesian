/** Calls of the WebAssembly module. Used by the worker and, without a browser, by the tests. */
interface Exports {
  memory: WebAssembly.Memory;
  input(length: number): number;
  output(): number;
  run(): number;
  version(): number;
}

export class WasmModule {
  readonly version: string;
  readonly #exports: Exports;

  constructor(module: WebAssembly.Module) {
    // No imports: the module can compute and nothing else.
    this.#exports = new WebAssembly.Instance(module, {}).exports as unknown as Exports;
    this.version = new TextDecoder().decode(this.#answer(this.#exports.version()));
  }

  /** Answers a packed request. */
  run(request: Uint8Array): { answer: Uint8Array<ArrayBuffer>; milliseconds: number } {
    const start = performance.now();
    const address = this.#exports.input(request.length);
    if (address === 0) throw new Error("The request is too long.");
    new Uint8Array(this.#exports.memory.buffer, address, request.length).set(request);
    const length = this.#exports.run();
    const milliseconds = performance.now() - start;
    return { answer: this.#answer(length), milliseconds };
  }

  #answer(length: number): Uint8Array<ArrayBuffer> {
    const { memory, output } = this.#exports;
    return new Uint8Array(memory.buffer as ArrayBuffer, output(), length).slice();
  }
}
