<script lang="ts">
  import { commands, keyText } from "../commands.ts";
  import type { Session } from "../session.svelte.ts";
  import Dialog from "./Dialog.svelte";
  import Typing from "./Typing.svelte";

  let { session }: { session: Session } = $props();
  const inPlot = [
    ["Arrows", "move the view, or the traced point"],
    ["Shift and arrows", "the same in large steps"],
    ["Enter", "bounds of the tile in the middle of the view"],
    ["Escape", "close, back to Select"],
    ["V, H, Z, T", "Select, Move, Zoom to a rectangle, Trace"],
  ];
  const inList = [
    ["Enter", "keep the equation and open a new line"],
    ["Alt and arrows up, down", "move the equation in the list"],
  ];
  const keyed = $derived(commands(session).filter((c) => c.keys && c.keys !== "T" && c.keys !== "Z"));
</script>

<Dialog title="Help" kind="page" onclose={() => (session.dialog = null)}>
  <!-- svelte-ignore a11y_no_noninteractive_tabindex -->
  <div class="help" tabindex="0" role="group" aria-label="Help">
    <div>
      <section class="sec">
        <h2>How to read the picture</h2>
        <p>The plotter divides the view into tiles and excludes those that contain no point of the curve. The curve is what is left. A line is therefore never thinner than what could not be excluded, and it can be wider than the curve.</p>
        <dl>
          <dt>Enclosed</dt><dd>Every point of the curve in this view lies inside the line.</dd>
          <dt>Tinted tiles</dt><dd>contain no point of one equation. Its number stands beside "Empty tiles of", on phones in the button and below the plot. + and &minus; give the sign of left minus right side. They say nothing about other equations.</dd>
          <dt>Hatched tiles</dt><dd>The formula has no value there, such as ln x for x below 0.</dd>
          <dt>Thin line</dt><dd>Undecided cells in which the formula may have no value, for example at a pole of tan x.</dd>
          <dt>Dotted line</dt><dd>A former curve. Nothing is stated about it.</dd>
          <dt>Stripes in two colours</dt><dd>Cells that belong to both curves.</dd>
          <dt>Filled areas</dt><dd>Cells that could not be decided. A larger depth, the affine method or a smaller view can decide more of them.</dd>
          <dt>Grey areas</dt><dd>No result yet.</dd>
        </dl>
      </section>
      <Typing />
    </div>
    <div>
      {#each [["Keys in the plot", inPlot], ["Keys in the list", inList]] as [title, rows] (title)}
        <section class="sec">
          <h2>{title}</h2>
          <table class="s"><tbody>{#each rows as string[][] as [k, what] (k)}<tr><td>{k}</td><td>{what}</td></tr>{/each}</tbody></table>
        </section>
      {/each}
      <section class="sec">
        <h2>Commands</h2>
        <table class="s">
          <tbody>
            <tr><td>{keyText("Mod+K")}</td><td>All commands</td></tr>
            {#each keyed as c (c.label)}<tr><td>{keyText(c.keys!)}</td><td>{c.label}</td></tr>{/each}
          </tbody>
        </table>
      </section>
    </div>
  </div>
</Dialog>

<style>
  .help {
    flex: 1;
    display: grid;
    grid-template-columns: 1fr 1fr;
    overflow: auto;
    min-height: 0;
  }
  .help:focus-visible {
    outline-offset: -2px;
  }
  dl {
    margin-top: 10px;
    display: grid;
    gap: 2px;
  }
  dt {
    font-weight: 600;
    margin-top: 6px;
  }
  dd,
  p {
    color: var(--ink2);
  }
  table {
    width: 100%;
    border-collapse: collapse;
  }
  td {
    padding: 4px 0;
    border-bottom: 1px solid var(--line);
  }
  td:first-child {
    padding-right: 16px;
    white-space: nowrap;
  }
  td:last-child {
    text-align: right;
    color: var(--ink2);
  }
  .sec {
    border-bottom: 0;
  }
  :global(:is([data-layout="upright"], [data-layout="phone"])) .help {
    display: block;
  }
</style>
