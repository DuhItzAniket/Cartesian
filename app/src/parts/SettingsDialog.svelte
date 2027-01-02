<script lang="ts">
  import storedText from "../../testdata/plots.txt?raw";
  import storedShapesText from "../../testdata/shapes.txt?raw";
  import storedRunsText from "../../testdata/runs.txt?raw";
  import { compareStoredPlots, medianTime, readStoredPlots } from "../stored-plots.ts";
  import { compareStoredRuns, readStoredRuns, TOLERANCE } from "../stored-runs.ts";
  import { compareStoredShapes, readStoredShapes, timedSurface } from "../stored-shapes.ts";
  import { messageOf, type Session } from "../session.svelte.ts";
  import Appearance from "./Appearance.svelte";
  import Dialog from "./Dialog.svelte";

  let { session }: { session: Session } = $props();
  const pages = ["Appearance", "Device check"] as const;
  let page = $state<(typeof pages)[number]>("Appearance");
  let check = $state<string[]>([]);
  let checking = $state(false);

  async function checkDevice() {
    checking = true;
    check = ["Running"];
    try {
      const stored = readStoredPlots(storedText);
      const different = await compareStoredPlots(session.engine, stored);
      const median = await medianTime(session.engine, 15);
      const shapes = readStoredShapes(storedShapesText);
      const otherShapes = await compareStoredShapes(session.engine, shapes);
      const runs = readStoredRuns(storedRunsText);
      const otherRuns = await compareStoredRuns(session.engine, runs);
      const times: number[] = [];
      for (let i = 0; i < 5; i++) times.push((await session.engine.surface(timedSurface)).engineMilliseconds);
      times.sort((a, b) => a - b);
      check = [
        `${stored.length - different.length} of ${stored.length} plots equal to the stored ones`,
        ...different.map(({ request }) => `Different: ${request.equation}, depth ${request.depth}`),
        `sin(x*y) = 0 at depth 8: ${median.toFixed(1)} ms in the engine (median of 15)`,
        `${shapes.length - otherShapes.length} of ${shapes.length} shapes equal to the stored ones`,
        ...otherShapes.map((s) => `Different: ${s.text}`),
        // Not equal bits: the control of the steps uses a function of the system, whose last digit can differ.
        `${runs.length - otherRuns.length} of ${runs.length} runs end as the stored ones, within ${TOLERANCE}`,
        ...otherRuns.map((r) => `Different: ${r.text}`),
        `Surface with 187,656 triangles: ${times[2].toFixed(0)} ms in the engine (median of 5)`,
        `${session.engine.place}, version ${__APP_VERSION__}`,
        navigator.userAgent,
      ];
    } catch (error) {
      check = [`The check failed: ${messageOf(error)}`];
    }
    checking = false;
  }
</script>

<Dialog title="Settings" kind="medium" onclose={() => (session.dialog = null)}>
  <div class="settings">
    <nav aria-label="Settings">
      {#each pages as p (p)}
        <button type="button" aria-current={p === page ? "page" : undefined} onclick={() => (page = p)}>{p}</button>
      {/each}
    </nav>
    <!-- svelte-ignore a11y_no_noninteractive_tabindex -->
    <section aria-label={page} tabindex="0">
      {#if page === "Appearance"}
        <Appearance />
      {:else}
        <button type="button" class="btn" onclick={checkDevice} disabled={checking}>Start the check</button>
        <ul data-test="check" aria-live="polite">
          {#each check as line (line)}<li>{line}</li>{/each}
        </ul>
      {/if}
    </section>
  </div>
</Dialog>

<style>
  .settings {
    flex: 1;
    display: grid;
    grid-template-columns: 11rem minmax(0, 1fr);
    min-height: 0;
  }
  nav {
    padding: 12px 0;
    border-right: 1px solid var(--line);
  }
  nav button {
    display: block;
    width: 100%;
    min-height: max(2.5rem, var(--ctl));
    padding: 0 12px 0 24px;
    border: 0;
    background: none;
    color: var(--ink2);
    text-align: left;
    cursor: pointer;
  }
  @media (hover: hover) {
    nav button:hover {
      color: var(--ink);
    }
  }
  nav button[aria-current] {
    background: var(--raised);
    box-shadow: inset 3px 0 var(--ink);
    color: var(--ink);
    font-weight: 600;
  }
  nav button:focus-visible,
  section:focus-visible {
    outline-offset: -2px;
  }
  section {
    min-width: 0;
    overflow: auto;
    padding: 20px 28px;
    background: var(--paper);
  }
  ul {
    display: grid;
    gap: 4px;
    margin-top: 14px;
  }
  li {
    overflow-wrap: anywhere;
  }
  :global([data-layout="phone"]) .settings {
    display: flex;
    flex-direction: column;
  }
  :global([data-layout="phone"]) nav {
    display: flex;
    flex: none;
    padding: 0;
    border-right: 0;
    border-bottom: 1px solid var(--line);
  }
  :global([data-layout="phone"]) nav button {
    flex: 1;
    width: auto;
    padding: 0 0.5rem;
    text-align: center;
  }
  :global([data-layout="phone"]) nav button[aria-current] {
    background: none;
    box-shadow: inset 0 -3px var(--ink);
  }
  :global([data-layout="phone"]) section {
    flex: 1;
    padding: 16px;
  }
</style>
