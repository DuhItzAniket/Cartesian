<script lang="ts">
  import { onMount } from "svelte";
  import type { FormulaNode } from "../engine/types.ts";
  import Formula from "../formula/Formula.svelte";
  import { hasMath, lineOf } from "../formula/text.ts";
  import { openPictures, pictureNames } from "../pictures.ts";
  import { shapeOf, shapeShort } from "../project/space.ts";
  import { messageOf, type Session } from "../session.svelte.ts";
  import Comparison from "./Comparison.svelte";
  import Dialog from "./Dialog.svelte";
  import { keyName, keyTables, notation, rightOf, shapeTyped, systemTyped, type KeyTable } from "./help.ts";
  import Icon from "./Icon.svelte";
  import Sign from "./Sign.svelte";
  import Swatch, { type SwatchKind } from "./Swatch.svelte";

  let { session }: { session: Session } = $props();
  const runs = openPictures.includes("simulate");
  const laws = openPictures.includes("data");
  const keyboard = $derived(session.keyboard || matchMedia("(pointer: fine)").matches);

  /** The keys of the open picture, and those that hold in all of them. */
  const isHere = ([title]: KeyTable) => title === pictureNames[session.picture] || title === "Everywhere" || (title === "List" && session.picture !== "data");

  // Once, although reading looks at the readings that are there.
  onMount(() => {
    notation.forEach((text) => void session.read(`y = ${text}`));
    void session.read(shapeTyped, "space");
  });
  const read = (text: string): FormulaNode | null => {
    const reading = session.reading(`y = ${text}`);
    return reading?.ok ? rightOf(reading.tree) : null;
  };
  const typed = $derived(notation.map((text) => ({ text, tree: read(text) })));
  const shape = $derived.by(() => {
    const reading = session.reading(shapeTyped, "space");
    return reading?.ok ? shapeOf(reading.text) : null;
  });

  const signs: readonly (readonly [SwatchKind, string])[] = [
    ["no value", "No value"],
    ["undecided", "Undecided"],
    ["thin", "Undecided, may have no value, as at a pole"],
    ["both", "Both curves"],
    ["pending", "No result yet"],
    ["former", "Former curve or surface. Nothing is stated."],
    ...(runs ? [["disagree", "Runs disagree"] as const] : []),
  ];

  let compared = $state(false);
  let licences = $state("");
  // The text is part of the application; nothing is fetched from a network.
  function openLicences() {
    if (licences) return;
    fetch("./licences.txt")
      .then(async (r) => (r.ok ? r.text() : Promise.reject(new Error(`status ${r.status}`))))
      .then((t) => (licences = t), (e: unknown) => (licences = `The text could not be read: ${messageOf(e)}`));
  }
</script>

{#snippet keysOf([title, rows]: KeyTable)}
  <section>
    <h2>{title}</h2>
    <table><tbody>{#each rows as [keys, what] (what)}<tr><td>{#each keys as key (key)}<kbd>{keyName(key)}</kbd>{/each}</td><td>{what}</td></tr>{/each}</tbody></table>
  </section>
{/snippet}

<Dialog title="Help" kind="page" onclose={() => (session.dialog = null)}>
  <!-- svelte-ignore a11y_no_noninteractive_tabindex -->
  <div class="help" tabindex="0" role="group" aria-label="Help">
    <div class={["columns", { keyboard }]}>
      <div>
        <h2 class="hidden-text">Evidence</h2>
        <dl>
          <div class="word"><dt class="green"><Sign kind="enclosed" />Enclosed</dt><dd>Every point of the curve in this view lies inside the line. The line can be wider than the curve.</dd></div>
          <div class="word"><dt><Sign kind="measured" />Measured</dt><dd>An error was measured at points{#if runs || laws}, or a difference to a second computation{/if}. It is not a bound: elsewhere it can be larger.</dd></div>
          <div class="word"><dt><Sign kind="preview" />Preview</dt><dd>Only sampled, or not finished.</dd></div>
          <div><dt>Surface</dt><dd>Never Enclosed. max is the largest distance to the formula at the test points. Parts smaller than a cell of the grid can be missing. With <span class="whole">F(x, y, z) = 0</span>, so can parts of any size: where left minus right side keeps its sign, or two sheets lie closer than a cell.</dd></div>
          <div><dt>Shape</dt><dd>The corners’ distance from the centre, against the exact one. Area and volume of a slice: not measured.</dd></div>
          <div><dt>Section</dt><dd>Can be Enclosed at rest. While it moves: Preview, the dotted cut of the triangles.</dd></div>
          {#if runs}<div><dt>Run</dt><dd>Never Enclosed. Δ is the largest difference to a finer run, not the error. Both runs can miss the same short impulse.</dd></div>{/if}
          {#if laws}<div><dt>Law</dt><dd>rms is the deviation at the data points. Nothing is measured between them. The list holds about 870 forms. Tried on synthetic data, no independent test.</dd></div>{/if}
        </dl>
        <details class="compared" ontoggle={(e) => (compared = e.currentTarget.open)}>
          <summary><Icon name="right" />Enclosed and sampled</summary>
          {#if compared}<Comparison {session} />{/if}
        </details>
      </div>
      <div>
        <h2 class="hidden-text">Picture</h2>
        <ul>
          <li><Swatch kind="tiles" /><span>No point of one equation <span class="button"><span class="hidden-text">(with several equations, its number is on the tile button)</span><Icon name="tiles" size={18} /><i class="nb" data-curve="1" aria-hidden="true">1</i></span>. Nothing about the others. + and &minus;: sign of left minus right side.</span></li>
          {#each signs as [kind, text] (kind)}<li><Swatch {kind} /><span>{text}</span></li>{/each}
        </ul>
        <h2 class="notation">Notation</h2>
        <table class="notations">
          <tbody>
            {#each typed as { text, tree } (text)}
              <tr><td>{text}</td><td>{#if tree && hasMath()}<Formula {tree} />{:else if tree}{lineOf(tree)}{/if}</td></tr>
            {/each}
            {#if runs}<tr><td>{systemTyped}</td><td>{pictureNames.simulate}</td></tr>{/if}
            {#if shape}<tr><td>{shapeTyped}</td><td>{shapeShort(shape)}</td></tr>{/if}
          </tbody>
        </table>
      </div>
      {#if keyboard}
        <div class="keys">
          {#each keyTables.filter(isHere) as table (table[0])}{@render keysOf(table)}{/each}
          <details>
            <summary><Icon name="right" />Other pictures</summary>
            {#each keyTables.filter((table) => !isHere(table)) as table (table[0])}{@render keysOf(table)}{/each}
          </details>
        </div>
      {/if}
    </div>
    <div class="about">
      <b>Cartesian {__APP_VERSION__}</b>
      <span>Trial version, not for use in publications.</span>
      <span>Engine {session.engineVersion}</span>
      <span>No network, no account, no telemetry.</span>
      <span>MIT licence</span>
      <details ontoggle={(e) => e.currentTarget.open && openLicences()}>
        <summary><Icon name="right" />Licences</summary>
        <!-- svelte-ignore a11y_no_noninteractive_tabindex -->
        <pre tabindex="0" aria-label="Licences" data-test="licences">{licences}</pre>
      </details>
    </div>
  </div>
</Dialog>

<style>
  .help {
    container-type: inline-size;
    flex: 1;
    min-height: 0;
    overflow: auto;
    padding: 14px 24px 8px;
    background: var(--paper);
  }
  .help:focus-visible {
    outline-offset: -2px;
  }
  .columns {
    display: grid;
    grid-template-columns: 23rem minmax(0, 17rem) minmax(0, 1fr);
    gap: 0 32px;
    align-content: start;
  }
  .columns:not(.keyboard) {
    grid-template-columns: minmax(0, 23fr) minmax(0, 17fr);
  }
  dl {
    display: grid;
    gap: 9px;
  }
  dt {
    font-weight: 600;
  }
  dd,
  li,
  td + td {
    color: var(--ink2);
  }
  dd {
    line-height: 1.42;
    text-wrap: pretty;
  }
  .word {
    padding-left: 1.875rem;
  }
  .word dt {
    position: relative;
    margin-bottom: 2px;
  }
  .word dt :global(.sign) {
    position: absolute;
    left: -1.875rem;
    top: 1px;
  }
  .green {
    color: var(--enclosed);
  }
  /* The terms without a sign stand in the line of their text. */
  dl > div:not(.word) > * {
    display: inline;
  }
  dl > div:not(.word) > dt {
    margin-right: 0.5em;
  }
  .whole {
    white-space: nowrap;
  }
  summary {
    width: fit-content;
    padding-right: 8px;
  }
  summary :global(svg) {
    width: 1.125rem;
    margin-left: -4px;
  }
  .compared {
    margin-top: 6px;
  }
  ul {
    display: grid;
    gap: 8px;
  }
  li {
    display: grid;
    grid-template-columns: 2.25rem minmax(0, 1fr);
    gap: 12px;
    line-height: 1.25rem;
  }
  /* The button of the tiles, as it stands beside the picture. */
  .button {
    position: relative;
    display: inline-block;
    width: 26px;
    height: 1.25rem;
    vertical-align: top;
    color: var(--ink);
  }
  .button .nb {
    position: absolute;
    right: 0;
    bottom: -2px;
    width: 15px;
    height: 15px;
    box-shadow: 0 0 0 1.5px var(--paper);
  }
  h2 {
    margin-bottom: 6px;
    line-height: 1.4;
  }
  .notation {
    margin: 12px 0 4px;
  }
  table {
    width: 100%;
    border-collapse: collapse;
    table-layout: fixed;
  }
  td {
    padding: 0;
    white-space: nowrap;
  }
  td:first-child {
    width: 9.5rem;
  }
  .notations td {
    height: 34px;
    vertical-align: middle;
  }
  /* Where the text is larger, the longest formula would meet the second column. */
  :global(:root:not([data-layout="wide"])) .notations td:first-child {
    width: 10.5rem;
  }
  .notations :global(math) {
    font-size: 1.05em;
    color: var(--ink);
  }
  .keys td {
    line-height: 1.4;
  }
  .keys section + section,
  .keys details section,
  .keys details {
    margin-top: 12px;
  }
  kbd {
    font: inherit;
  }
  kbd + kbd {
    margin-left: 12px;
  }
  .about {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 2px 20px;
    margin-top: 8px;
    padding-top: 4px;
    border-top: 1px solid var(--line);
    color: var(--ink2);
  }
  .about b,
  .about summary {
    color: var(--ink);
  }
  .about details[open] {
    flex-basis: 100%;
  }
  pre {
    height: 20rem;
    margin: 2px 0 8px;
    padding: 10px;
    overflow: auto;
    border: 1px solid var(--line);
    font: 0.8125rem/1.4 ui-monospace, Menlo, Consolas, monospace;
    white-space: pre-wrap;
    overflow-wrap: anywhere;
  }
  /* Below this width the keys have no column of their own. */
  @container (max-width: 62.4rem) {
    .columns {
      grid-template-columns: minmax(0, 23fr) minmax(0, 17fr);
    }
    .keys {
      grid-column: 1 / -1;
      columns: 2;
      column-gap: 32px;
      margin-top: 16px;
    }
    .keys section {
      break-inside: avoid;
    }
    /* One line on a tablet, so that nothing is left for a second one below the border. */
    .about {
      column-gap: 14px;
      margin-top: 2px;
      padding-top: 2px;
      font-size: var(--fs-s);
    }
    .keys section:first-child {
      margin-top: 0;
    }
  }
  @container (max-width: 42rem) {
    .columns,
    .columns:not(.keyboard) {
      grid-template-columns: minmax(0, 1fr);
    }
    .columns > div + div {
      margin-top: 16px;
    }
    .keys {
      columns: 1;
    }
    .notations td {
      height: 40px;
    }
    .notations td:first-child,
    .keys td:first-child {
      width: 10.5rem;
    }
    .about {
      display: grid;
    }
  }
  /* With large text on a phone the two columns stand below each other. */
  @container (max-width: 17.5rem) {
    tr,
    td,
    .notations td,
    :is(.notations, .keys) td:first-child {
      display: block;
      width: auto;
      height: auto;
      white-space: normal;
      overflow-wrap: anywhere;
    }
    tr {
      margin-bottom: 10px;
    }
  }
  :global([data-layout="phone"]) .help {
    padding: 14px 16px;
  }
</style>
