<script lang="ts">
  import storedText from "../../testdata/plots.txt?raw";
  import storedShapesText from "../../testdata/shapes.txt?raw";
  import { compareStoredPlots, medianTime, readStoredPlots } from "../stored-plots.ts";
  import { compareStoredShapes, readStoredShapes, timedSurface } from "../stored-shapes.ts";
  import { messageOf, type Session } from "../session.svelte.ts";
  import Appearance from "./Appearance.svelte";
  import Dialog from "./Dialog.svelte";
  import Logo from "./Logo.svelte";
  import { settings } from "../appearance/settings.svelte.ts";

  let { session }: { session: Session } = $props();
  const pages = ["Appearance", "Device check", "About and licences"] as const;
  let page = $state<(typeof pages)[number]>("Appearance");
  let check = $state<string[]>([]);
  let checking = $state(false);
  let licences = $state("");

  async function checkDevice() {
    checking = true;
    check = ["Running"];
    try {
      const stored = readStoredPlots(storedText);
      const different = await compareStoredPlots(session.engine, stored);
      const median = await medianTime(session.engine, 15);
      const shapes = readStoredShapes(storedShapesText);
      const otherShapes = await compareStoredShapes(session.engine, shapes);
      const times: number[] = [];
      for (let i = 0; i < 5; i++) times.push((await session.engine.surface(timedSurface)).engineMilliseconds);
      times.sort((a, b) => a - b);
      check = [
        `${stored.length - different.length} of ${stored.length} plots equal to the stored ones`,
        ...different.map(({ request }) => `Different: ${request.equation}, depth ${request.depth}`),
        `sin(x*y) = 0 at depth 8: ${median.toFixed(1)} ms in the engine (median of 15)`,
        `${shapes.length - otherShapes.length} of ${shapes.length} shapes equal to the stored ones`,
        ...otherShapes.map((s) => `Different: ${s.text}`),
        `Surface with 187,656 triangles: ${times[2].toFixed(0)} ms in the engine (median of 5)`,
        `${session.engine.place}, version ${__APP_VERSION__}`,
        navigator.userAgent,
      ];
    } catch (error) {
      check = [`The check failed: ${messageOf(error)}`];
    }
    checking = false;
  }

  // The text is part of the application; nothing is fetched from a network.
  $effect(() => {
    if (page !== "About and licences" || licences) return;
    fetch("./licences.txt")
      .then(async (r) => (r.ok ? r.text() : Promise.reject(new Error(`status ${r.status}`))))
      .then((t) => (licences = t), (e: unknown) => (licences = `The text could not be read: ${messageOf(e)}`));
  });
</script>

<Dialog title="Settings" kind="page" onclose={() => (session.dialog = null)}>
  <div class="settings">
    <nav aria-label="Settings">
      {#each pages as p (p)}
        <button type="button" aria-current={p === page ? "page" : undefined} onclick={() => (page = p)}>{p}</button>
      {/each}
    </nav>
    <!-- svelte-ignore a11y_no_noninteractive_tabindex -->
    <section aria-labelledby="page" tabindex="0">
      <h2 id="page">{page}</h2>
      {#if page === "Appearance"}
        <Appearance />
      {:else if page === "Device check"}
        <p class="m">Compares plots and shapes of this device with the stored set of the project and measures the time.</p>
        <button type="button" class="btn" onclick={checkDevice} disabled={checking}>Start the check</button>
        <ul data-test="check" aria-live="polite">
          {#each check as line (line)}<li>{line}</li>{/each}
        </ul>
      {:else}
        <div class="about">
          <Logo choice={settings.choices.logo} size={64} />
          <p><b>Cartesian {__APP_VERSION__}</b><br /><span class="m">Trial version, not for use in publications. Engine {session.engineVersion}, {session.engine.place}. MIT licence.</span></p>
        </div>
        <p class="m">The application works without a network, an account and telemetry. The text below names all parts of others with their licences, also the fonts Source Sans 3 and STIX Two Math under the SIL Open Font License 1.1.</p>
        <!-- svelte-ignore a11y_no_noninteractive_tabindex -->
        <pre tabindex="0" aria-label="Licences" data-test="licences">{licences}</pre>
      {/if}
    </section>
  </div>
</Dialog>

<style>
  .settings {
    flex: 1;
    display: grid;
    grid-template-columns: 14rem minmax(0, 1fr);
    min-height: 0;
  }
  nav {
    padding: 14px 0;
    border-right: 1px solid var(--line);
  }
  nav button {
    display: block;
    width: 100%;
    min-height: max(2.5rem, var(--ctl));
    padding: 0 20px;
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
    display: flex;
    flex-direction: column;
    align-items: flex-start;
    gap: 14px;
    min-width: 0;
    overflow: auto;
    padding: 1.5rem 2.5rem 2rem;
    background: var(--paper);
  }
  h2 {
    font-size: 1.375rem;
  }
  .about {
    display: flex;
    align-items: center;
    gap: 16px;
  }
  li {
    overflow-wrap: anywhere;
  }
  pre {
    width: 100%;
    min-height: 12rem;
    flex: 1;
    overflow: auto;
    border: 1px solid var(--line);
    padding: 10px;
    font-size: 0.8125rem;
    font-family: ui-monospace, Menlo, Consolas, monospace;
    white-space: pre-wrap;
    overflow-wrap: anywhere;
  }
  :global(:is([data-layout="phone"], [data-layout="upright"])) .settings {
    display: flex;
    flex-direction: column;
  }
  :global(:is([data-layout="phone"], [data-layout="upright"])) nav {
    display: flex;
    padding: 0;
    border-right: 0;
    border-bottom: 1px solid var(--line);
    flex: none;
    flex-wrap: wrap;
  }
  :global(:is([data-layout="phone"], [data-layout="upright"])) nav button {
    width: auto;
    flex: 1 0 auto;
    padding: 0 0.8rem;
    text-align: center;
  }
  :global(:is([data-layout="phone"], [data-layout="upright"])) nav button[aria-current] {
    box-shadow: inset 0 -3px var(--ink);
  }
  :global(:is([data-layout="phone"], [data-layout="upright"])) section {
    flex: 1;
    padding: 16px;
  }
  :global([data-layout="phone"]) h2 {
    display: none;
  }
</style>
