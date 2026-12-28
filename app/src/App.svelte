<script lang="ts">
  import { createEngine } from "#engine";
  import storedText from "../testdata/plots.txt?raw";
  import { PlotError, type PlotRequest, type PlotResult } from "./engine/types.ts";
  import { LatestPlot } from "./plot/latest.ts";
  import { firstCamera, rangeText, sameView, viewOf, type Camera, type Size } from "./plot/view.ts";
  import PlotView from "./PlotView.svelte";
  import { compareStoredPlots, medianTime, readStoredPlots } from "./stored-plots.ts";

  const examples = [
    ["Touching circle", "(x^2 + y^2 - 9)^2 = 0"],
    ["Hyperbolas", "sin(x*y) = 0"],
    ["Lemniscate", "(x^2 + y^2)^2 = 9*(x^2 - y^2)"],
    ["Elliptic curve", "y^2 = x^3 - 2*x + 0.7"],
    ["Wave", "y = sin(x)"],
    ["Dense curve", "exp(sin(x) + cos(y)) = sin(exp(x + y))"],
  ];

  let equation = $state(examples[0][1]);
  let depth = $state(8);
  let theme = $state("system");
  let camera = $state<Camera | null>(null);
  let size = $state<Size>({ width: 1, height: 1 });
  /** The last answer of the engine. The input may have changed since. */
  let answer = $state.raw<{ request: PlotRequest; result: PlotResult | null; problem: PlotError | null } | null>(null);
  /** The engine has been working for so long that the page must say so. */
  let late = $state(false);
  let check = $state<string[]>([]);
  let checking = $state(false);
  let licences = $state("");

  const engine = createEngine();
  const plots = new LatestPlot(engine, (outcome) => {
    const { request } = outcome;
    if ("result" in outcome) {
      answer = { request, result: outcome.result, problem: null };
    } else {
      const { error } = outcome;
      const problem = error instanceof PlotError ? error : new PlotError("internal", String(error));
      answer = { request, result: null, problem };
    }
  });

  const wanted = $derived<PlotRequest | null>(camera && { equation, view: viewOf(camera, size), depth });
  $effect(() => {
    if (wanted) plots.request(wanted);
  });

  const samePlot = $derived(answer?.request.equation === equation && answer.request.depth === depth);
  const upToDate = $derived(samePlot && wanted !== null && sameView(answer!.request.view, wanted.view));
  // Most plots take a few milliseconds. Without the delay the page would flicker at every key.
  $effect(() => {
    void answer;
    late = false;
    if (upToDate) return;
    const timer = setTimeout(() => (late = true), 100);
    return () => clearTimeout(timer);
  });

  // Nothing of an old plot, neither curve nor words, may stand beside another equation or depth.
  const shown = $derived(samePlot || !late ? answer : null);
  const result = $derived(shown?.result ?? null);
  const problem = $derived(shown?.problem ?? null);

  // Before the plot is drawn again, because it reads the colours of the document.
  $effect.pre(() => {
    if (theme === "system") delete document.documentElement.dataset.theme;
    else document.documentElement.dataset.theme = theme;
  });

  const isExample = $derived(examples.some(([, text]) => text === equation));
  const share = $derived(result ? percent(result.markedShare) : "");
  const description = $derived.by(() => {
    if (!result) return problem ? "Plot without a curve" : "Plot without a curve yet";
    return `Plot of ${result.settings.equation}, ${rangeText(result.settings.view)}, ${share} of the view marked`;
  });

  function percent(value: number): string {
    if (value === 0) return "0 %";
    if (value < 0.0001) return "less than 0.01 %";
    return `${(100 * value).toFixed(value < 0.1 ? 2 : 1)} %`;
  }

  function choose(e: Event) {
    const { value } = e.currentTarget as HTMLSelectElement;
    if (!value) return;
    equation = value;
    camera = firstCamera(size);
  }

  /** The text is part of the application; nothing is fetched from a network. */
  async function showLicences(e: Event) {
    if (licences || !(e.currentTarget as HTMLDetailsElement).open) return;
    try {
      const response = await fetch("./licences.txt");
      if (!response.ok) throw new Error(`status ${response.status}`);
      licences = await response.text();
    } catch (error) {
      licences = `The text could not be read: ${String(error)}`;
    }
  }

  async function checkDevice() {
    checking = true;
    check = ["Running"];
    try {
      const stored = readStoredPlots(storedText);
      const different = await compareStoredPlots(engine, stored);
      const median = await medianTime(engine, 15);
      check = [
        `${stored.length - different.length} of ${stored.length} plots equal to the stored ones`,
        ...different.map(({ request }) => `Different: ${request.equation}, depth ${request.depth}`),
        `sin(x*y) = 0 at depth 8: ${median.toFixed(1)} ms in the engine (median of 15)`,
        `${engine.place}, version ${__APP_VERSION__}`,
        navigator.userAgent,
      ];
    } catch (error) {
      check = [`The check failed: ${error instanceof Error ? error.message : String(error)}`];
    }
    checking = false;
  }
</script>

<main>
  <section class="input" aria-label="Equation">
    <label for="equation">Equation in x and y</label>
    <input
      id="equation"
      type="text"
      bind:value={equation}
      autocapitalize="off"
      autocomplete="off"
      autocorrect="off"
      spellcheck="false"
      enterkeyhint="done"
      aria-invalid={problem !== null}
      aria-describedby="problem"
      onkeydown={(e) => e.key === "Enter" && e.currentTarget.blur()}
    />
    <p id="problem" class="problem" role="alert">
      {#if problem}
        {#if problem.position !== null}Character {problem.position + 1}:{/if}
        {problem.message}
      {/if}
    </p>
    <div class="row">
      <label class="example">
        <span>Example</span>
        <select value={isExample ? equation : ""} onchange={choose}>
          <option value="" disabled>Own equation</option>
          {#each examples as [name, text] (text)}
            <option value={text}>{name}</option>
          {/each}
        </select>
      </label>
      <label class="depth">
        <span>Depth {depth}</span>
        <input type="range" min="4" max="10" step="1" bind:value={depth} />
      </label>
    </div>
  </section>

  <PlotView bind:camera bind:size {result} {theme} {description} />

  <section class="result" aria-label="Result" aria-busy={late}>
    <p class="evidence" role="status">
      {#if result && late}
        <strong>Plotting the new view.</strong> The picture and the numbers still belong to the view before it.
      {:else if late}
        <strong>Plotting.</strong> The engine has not finished this equation.
      {:else if result?.markedCells === 0}
        <strong>Empty.</strong> No cell is marked: the view contains no point of the curve.
      {:else if result}
        <strong>{result.evidence}.</strong> Every point of the curve in this view lies in a marked cell. A marked cell
        may contain no point of the curve.
      {:else}
        <strong>No result.</strong>
      {/if}
    </p>
    <dl>
      <div>
        <dt>Marked area</dt>
        <dd data-test="share">{result ? `${share}, ${result.markedCells} cells` : "none"}</dd>
      </div>
      <div>
        <dt>Time in the engine</dt>
        <dd data-test="time">{result ? `${result.engineMilliseconds.toFixed(1)} ms` : "none"}</dd>
      </div>
    </dl>

    <details>
      <summary>What this rests on</summary>
      <p>
        A cell stays unmarked only if interval arithmetic with outward rounding shows that both sides of the equation
        differ everywhere in it. This assumes that the processor rounds as IEEE 754 prescribes.
      </p>
      {#if result?.usesLibraryFunctions}
        <p>
          This equation also uses sin, cos, exp, ln or a general power. Their error is assumed to be at most two units in
          the last place. The assumption was tested on samples under Linux. It is not proved, and it was not tested on
          other systems.
        </p>
      {/if}
      {#if result}
        <p data-test="provenance">
          Method {result.method}, engine {result.engineVersion}, depth {result.settings.depth}, {result.evaluations}
          evaluations, {result.excludedTiles} excluded tiles. {result.place}.
        </p>
      {/if}
    </details>

    <details>
      <summary>Check this device</summary>
      <p>Compares plots of this device with the stored set and measures the time.</p>
      <button onclick={checkDevice} disabled={checking}>Start the check</button>
      <ul data-test="check" aria-live="polite">
        {#each check as line (line)}<li>{line}</li>{/each}
      </ul>
    </details>

    <details ontoggle={showLicences}>
      <summary>Licences</summary>
      <!-- svelte-ignore a11y_no_noninteractive_tabindex -->
      <pre tabindex="0" data-test="licences">{licences}</pre>
    </details>

    <label class="theme">
      <span>Colours</span>
      <select bind:value={theme}>
        <option value="system">As the system</option>
        <option value="light">Light</option>
        <option value="dark">Dark</option>
      </select>
    </label>
    <p class="version">Cartesian {__APP_VERSION__}. Trial version, not for use in publications.</p>
  </section>
</main>

<style>
  main {
    display: grid;
    height: 100%;
    grid-template: "input plot" auto "result plot" minmax(0, 1fr) / 360px minmax(0, 1fr);
    padding-top: env(safe-area-inset-top);
    padding-left: env(safe-area-inset-left);
  }
  main > :global(.view) {
    grid-area: plot;
    border-left: 1px solid var(--line);
  }
  .input {
    grid-area: input;
    padding: 16px 16px 8px;
  }
  .result {
    grid-area: result;
    overflow: auto;
    padding: 8px 16px calc(16px + env(safe-area-inset-bottom));
  }
  label {
    display: block;
    font-weight: 600;
  }
  label span {
    display: block;
    font-size: 14px;
    font-weight: 400;
    color: var(--ink-2);
  }
  #equation {
    width: 100%;
    margin-top: 4px;
    font: 17px/1.4 ui-monospace, "SF Mono", Menlo, Consolas, "Roboto Mono", monospace;
  }
  #equation[aria-invalid="true"] {
    border-color: var(--problem);
  }
  .problem {
    margin: 4px 0;
    min-height: 1.45em;
    font-size: 14px;
    color: var(--problem);
    overflow-wrap: anywhere;
  }
  .row {
    display: grid;
    grid-template-columns: minmax(0, 3fr) minmax(0, 2fr);
    gap: 12px;
  }
  select,
  input[type="range"] {
    width: 100%;
  }
  input[type="range"] {
    height: 44px;
    margin: 0;
    accent-color: var(--curve);
  }
  .evidence {
    margin: 0 0 8px;
  }
  dl {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 12px;
    margin: 0 0 8px;
  }
  dt {
    font-size: 14px;
    color: var(--ink-2);
  }
  dd {
    margin: 0;
    font-variant-numeric: tabular-nums;
  }
  details {
    border-top: 1px solid var(--line);
  }
  summary {
    padding: 10px 0;
    cursor: pointer;
  }
  details p,
  details ul {
    margin: 0 0 10px;
    font-size: 15px;
    overflow-wrap: anywhere;
  }
  details ul {
    padding: 0;
    margin-top: 10px;
    list-style: none;
  }
  pre {
    max-height: 50vh;
    margin: 0 0 10px;
    overflow: auto;
    font-size: 12px;
    white-space: pre-wrap;
    overflow-wrap: anywhere;
  }
  .theme {
    border-top: 1px solid var(--line);
    padding-top: 10px;
  }
  .version {
    margin: 12px 0 0;
    font-size: 14px;
    color: var(--ink-2);
  }

  @media (max-width: 760px) {
    main {
      grid-template: "input" auto "plot" minmax(0, 1fr) "result" auto / minmax(0, 1fr);
    }
    main > :global(.view) {
      border: solid var(--line);
      border-width: 1px 0;
    }
    .input {
      padding: 10px 12px 6px;
    }
    .result {
      max-height: 34vh;
      padding: 8px 12px calc(12px + env(safe-area-inset-bottom));
    }
  }

  /* A phone on its side: the panel becomes narrow and scrolls as a whole. */
  @media (max-height: 480px) and (min-width: 560px) {
    main {
      grid-template: "input plot" auto "result plot" minmax(0, 1fr) / minmax(240px, 40%) minmax(0, 1fr);
    }
    .input {
      padding: 8px 12px 0;
    }
  }
</style>
