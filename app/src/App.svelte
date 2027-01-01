<script lang="ts">
  import { onMount, untrack } from "svelte";
  import { createEngine } from "#engine";
  import { system } from "#system";
  import { settings } from "./appearance/settings.svelte.ts";
  import { closedByBack, layers } from "./back.svelte.ts";
  import { runByKey } from "./commands.ts";
  import CommandDialog from "./parts/CommandDialog.svelte";
  import Dialog from "./parts/Dialog.svelte";
  import EquationList from "./parts/EquationList.svelte";
  import ExportDialog from "./parts/ExportDialog.svelte";
  import FirstStart from "./parts/FirstStart.svelte";
  import FormulaKeys from "./parts/FormulaKeys.svelte";
  import HelpDialog from "./parts/HelpDialog.svelte";
  import IconButton from "./parts/IconButton.svelte";
  import Inspector from "./parts/Inspector.svelte";
  import Line from "./parts/Line.svelte";
  import Notice from "./parts/Notice.svelte";
  import PlaceSwitch from "./parts/PlaceSwitch.svelte";
  import PlotView from "./parts/PlotView.svelte";
  import SpaceExport from "./parts/SpaceExport.svelte";
  import SpaceInspector from "./parts/SpaceInspector.svelte";
  import SpaceView from "./parts/SpaceView.svelte";
  import SettingsDialog from "./parts/SettingsDialog.svelte";
  import TileLegend from "./parts/TileLegend.svelte";
  import Toolbar from "./parts/Toolbar.svelte";
  import Tools from "./parts/Tools.svelte";
  import TopBar from "./parts/TopBar.svelte";
  import { lineOf } from "./line.ts";
  import { Session } from "./session.svelte.ts";
  import { isEmpty } from "./project/project.ts";
  import { dataView } from "./data/view.ts";
  import { simulateView } from "./simulate/view.ts";
  import { shapeTitle } from "./project/space.ts";
  import { sectionName } from "./space/scene.ts";

  const session = new Session(createEngine());

  // Reads new texts and asks for plots.
  $effect(() => {
    void [session.project, session.draft, session.view, session.known, session.start, session.restless, session.tilesId];
    untrack(() => session.follow());
  });

  // Before the plot is drawn again, because it uses the same colours.
  $effect.pre(() => settings.apply());
  $effect.pre(() => settings.watchFont());

  $effect(() => {
    void [session.project, session.start];
    const timer = setTimeout(() => session.autosave(), 400);
    return () => clearTimeout(timer);
  });

  /**
   * Arrangement of the page. It follows the width in relation to the size of the text, so that large text
   * leads to the same arrangement as a small window.
   */
  let width = $state(innerWidth);
  let height = $state(innerHeight);
  const layout = $derived.by(() => {
    const [w, h] = [width / settings.textScale, height / settings.textScale];
    if (w >= 1200) return "wide";
    // A very low window has no room for the picture above the list.
    if ((h < 500 && w >= 560) || (h < 400 && w >= 440)) return "flat";
    if (w >= 900) return "tablet";
    return w >= 700 ? "upright" : "phone";
  });
  $effect.pre(() => {
    document.documentElement.dataset.layout = layout;
  });
  const phone = $derived(layout === "phone");

  /** What a picture with a view of its own puts into the places of the page. Null for the plane and space. */
  const own = $derived(session.picture === "simulate" ? simulateView : session.picture === "data" ? dataView : null);

  let touch = $state(matchMedia("(pointer: coarse)").matches);
  let letters = $state(false);
  /** The field of the first page is in use. */
  let firstField = $state(false);
  /** The keys for formulas take the place of the keyboard of the system on phones. */
  const typing = $derived(session.start ? firstField : session.editing !== null || session.fieldOpen);
  const small = $derived(phone || layout === "flat");
  const keys = $derived(small && touch && typing && !letters);
  /** One of the two keyboards takes a part of a small window. The picture and the open line share the rest. */
  const tight = $derived(small && touch && typing);
  $effect(() => {
    if (!typing) letters = false;
  });

  /**
   * Height that the keyboard of the system covers without making the window smaller, as on an iPhone. Android and its
   * browsers make the window smaller.
   */
  let covered = $state(0);
  $effect(() => {
    const seen = window.visualViewport;
    if (!seen) return;
    const look = () => {
      const missing = Math.round(innerHeight - seen.height);
      // Less than any keyboard is a bar of the browser, and an enlarged page is not a covered one.
      covered = missing > 100 && seen.scale < 1.05 ? missing : 0;
      if (covered > 0) scrollTo(0, 0);
    };
    seen.addEventListener("resize", look);
    return () => seen.removeEventListener("resize", look);
  });
  $effect(() => document.documentElement.style.setProperty("--covered", `${covered}px`));

  // Back on Android closes what was opened last: a menu or a dialog (they say so themselves), the keys and the open
  // line, a tool, a box in the plot, a section that was switched on, a shape that turns by itself, the first page over a
  // project. Then it leaves the application. What a file contains is not taken away.
  closedByBack(() => session.start && !isEmpty(session.project), () => (session.start = false));
  closedByBack(() => !session.start && session.picture === "plane" && session.tool !== "select", () => session.useTool("select"));
  const spatial = $derived(!session.start && session.inSpace);
  closedByBack(() => spatial && session.spaceTool !== "turn", () => (session.spaceTool = "turn"));
  closedByBack(() => spatial && session.sectionOpened && session.project.space.section !== null, () => session.toggleSection());
  closedByBack(() => spatial && session.playing, () => (session.playing = false));
  closedByBack(() => session.shownTile !== null, () => (session.tile = null));
  closedByBack(
    () => typing,
    () => {
      (document.activeElement as HTMLElement | null)?.blur();
      if (session.editing !== null) session.leave(session.editing);
    },
  );
  onMount(() => system.takeBack(layers.back));

  /** Opens the keyboard of the system in place of the formula keys. */
  function useLetters() {
    const input = document.activeElement as HTMLInputElement | null;
    letters = true;
    // The web views look at `inputmode` when the field gets the focus.
    requestAnimationFrame(() => {
      if (!input) return;
      const caret = input.selectionStart;
      const id = session.editing;
      input.blur();
      if (id !== null) session.editing = id;
      input.focus();
      input.setSelectionRange(caret, caret);
      letters = true;
    });
  }

  const detailsTitle = $derived.by(() => {
    if (session.inSpace && session.atSection && session.project.space.section) return `Section ${sectionName(session.project.space.section)}`;
    if (own) return own.names.details;
    if (session.selected === null) return "Details";
    const e = session.equation(session.selected);
    return e?.shape ? shapeTitle(e.shape) : `${session.inSpace ? "Surface" : "Equation"} ${session.numberOf(session.selected)}`;
  });

  /** The details have a place of their own beside or below the picture. */
  const docked = $derived(layout === "wide" || layout === "upright");
  $effect.pre(() => void (session.detailsInSight = docked));
</script>

<svelte:window
  bind:innerWidth={width}
  bind:innerHeight={height}
  onpointerdown={(e) => (touch = e.pointerType === "touch" || (e.pointerType !== "mouse" && touch))}
  onkeydown={(e) => {
    if (!e.defaultPrevented && runByKey(session, e)) e.preventDefault();
  }}
  onpagehide={() => session.rest()}
/>
<svelte:document onvisibilitychange={() => document.visibilityState === "hidden" && session.rest()} />

<div class={["app", layout, { keyed: tight }]}>
  <TopBar {session} {layout} />
  {#if session.start}
    <div class="first">
      <FirstStart {session} {layout} {keys} onfield={(open) => (firstField = open)} />
      {#if keys}<FormulaKeys onletters={useLetters} />{/if}
    </div>
  {:else}
    <main class="work">
      <aside class="side list" aria-label={own?.names.sheet ?? "Equations and parameters"}>
        {#if layout === "flat" && !tight}<div class="places"><PlaceSwitch {session} /></div>{/if}
        {#if own}<own.Sheet {session} {layout} {keys} />{:else}<EquationList {session} {keys} />{/if}
      </aside>
      <section class="mid" aria-label={own?.names.picture ?? "Plot"}>
        {#if !small && own}<div class="places alone"><PlaceSwitch {session} /></div>
        {:else if !small}<Toolbar {session} {layout} />{/if}
        {#if phone && !tight}
          <div class="places">
            <PlaceSwitch {session} />
            {#if session.inSpace && !session.shapeShown}
              <IconButton icon="section" label="Section plane" pressed={session.project.space.section !== null} onclick={() => session.toggleSection()} />
            {/if}
          </div>
        {/if}
        {#if own}
          <div class="stage">
            <div class="picture"><own.View {session} {layout} /></div>
            <Tools commands={own.commands(session)} tools={own.tools} few={own.few} {small} />
          </div>
          {#if own.Controls}
            <Line {session} {layout} content={own.line(session)}>{#snippet controls()}<own.Controls {session} {layout} />{/snippet}</Line>
          {:else}<Line {session} {layout} content={own.line(session)} />{/if}
        {:else}
          {#if session.inSpace}<SpaceView {session} {layout} />{:else}<PlotView {session} {layout} />{/if}
          <Line {session} {layout} content={lineOf(session, layout === "wide")}>{#snippet legend()}<TileLegend {session} />{/snippet}</Line>
        {/if}
      </section>
      {#if docked}
        <aside class="side inspector" aria-label="Inspector">{#if own}<div class="head"><h2>{detailsTitle}</h2></div><own.Details {session} />{:else if session.inSpace}<SpaceInspector {session} />{:else}<Inspector {session} />{/if}</aside>
      {/if}
      {#if keys}<FormulaKeys system={own === simulateView} onletters={useLetters} ondone={() => session.editing !== null && session.keep(session.editing)} />{/if}
    </main>
  {/if}

  <!-- Everywhere else a message takes the place of the line for its time. -->
  {#if session.notice && session.start}<Notice {session} floating />{/if}
</div>

{#if session.dialog === "export" && own}{#if own.Export}<own.Export {session} {layout} />{/if}
{:else if session.dialog === "export" && session.inSpace}<SpaceExport {session} {layout} />
{:else if session.dialog === "export"}<ExportDialog {session} {layout} />
{:else if session.dialog === "settings"}<SettingsDialog {session} />
{:else if session.dialog === "help"}<HelpDialog {session} />
{:else if session.dialog === "commands"}<CommandDialog {session} />
{:else if session.dialog === "details"}
  <Dialog title={detailsTitle} kind="panel" onclose={() => (session.dialog = null)}>
    {#if own}<own.Details {session} />{:else if session.inSpace}<SpaceInspector {session} headed={false} />{:else}<Inspector {session} headed={false} />{/if}
  </Dialog>
{/if}

<style>
  .app {
    position: relative;
    display: grid;
    grid-template: auto minmax(0, 1fr) / minmax(0, 1fr);
    height: calc(100% - var(--covered, 0px));
    padding: env(safe-area-inset-top) env(safe-area-inset-right) 0 env(safe-area-inset-left);
  }
  .first {
    display: grid;
    grid-template-rows: minmax(0, 1fr) auto;
    min-height: 0;
  }
  .work {
    display: grid;
    grid-template-columns: 20rem minmax(0, 1fr) 20rem;
    grid-template-rows: minmax(0, 1fr);
    min-height: 0;
  }
  .list {
    border-right: 1px solid var(--line);
  }
  .inspector {
    border-left: 1px solid var(--line);
  }
  .mid {
    display: flex;
    flex-direction: column;
    min-width: 0;
    min-height: 0;
  }
  .places {
    display: flex;
    gap: 6px;
    flex: none;
    padding: 6px 12px;
    background: var(--panel);
    border-bottom: 1px solid var(--line);
  }
  .places > :global(.seg) {
    flex: 1;
  }
  .alone > :global(.seg) {
    flex: none;
  }
  .stage {
    position: relative;
    flex: 1;
    display: flex;
    min-height: 0;
  }
  .picture {
    position: relative;
    flex: 1;
    min-width: 0;
  }
  .tablet .work {
    grid-template-columns: 18rem minmax(0, 1fr);
  }
  /* Upright: the plot across the full width, list and inspector side by side below it. */
  .upright .work {
    grid-template-columns: 22rem minmax(0, 1fr);
    grid-template-rows: minmax(0, 54fr) minmax(0, 46fr);
  }
  .upright .mid {
    grid-column: 1 / -1;
    grid-row: 1;
    border-bottom: 1px solid var(--line);
  }
  .upright .inspector {
    border-left: 0;
  }
  .phone .work {
    display: flex;
    flex-direction: column;
  }
  /* The plot takes what the list leaves, and two fifths of the window if a part of the list stays in sight. */
  .phone .mid {
    flex: 1 0 auto;
    border-bottom: 1px solid var(--line);
  }
  .phone .mid > :global(:is(.plot, .stage)) {
    flex: 1 0 max(100px, min(180px, 100vh - 258px), min(41vh, 100vh - 424px));
  }
  .phone .list {
    order: 2;
    flex: 0 1 auto;
    border-right: 0;
    padding-bottom: env(safe-area-inset-bottom);
  }
  /* Not seen on phones, but still the headings of what follows. */
  .phone .list :global(.head),
  .phone .list :global(#parameters) {
    position: absolute;
    width: 1px;
    height: 1px;
    min-height: 0;
    overflow: hidden;
    clip-path: inset(50%);
  }
  .phone .list :global(.head .btn) {
    display: none;
  }
  .phone :global(.keys) {
    order: 3;
  }
  /* While one of the keyboards is open there is room for the picture and one equation. */
  .phone.keyed .mid {
    flex: 1;
    min-height: 0;
  }
  .phone.keyed .mid > :global(:is(.plot, .stage)) {
    flex: 1 0 min(100px, 16vh);
    height: auto;
  }
  .phone.keyed .list {
    flex: none;
    max-height: 45%;
    padding-bottom: 0;
  }
  .keyed .list :global(.eq:not(.open)),
  .keyed .list :global(.cut),
  .keyed .list :global(.shapes),
  .keyed .list :global(.away),
  .keyed .list :global(.add),
  .keyed .list :global(.hint),
  .keyed .list :global(.params) {
    display: none;
  }
  .flat .work {
    grid-template-columns: minmax(16rem, 40%) minmax(0, 1fr);
  }
  .flat.keyed .work {
    grid-template-rows: minmax(0, 1fr) auto;
  }
  .flat.keyed :global(.keys) {
    grid-column: 1 / -1;
  }
  .flat .list {
    padding-bottom: env(safe-area-inset-bottom);
  }
</style>
