<script lang="ts">
  import { onMount, untrack } from "svelte";
  import { createEngine } from "#engine";
  import { system } from "#system";
  import { settings } from "./appearance/settings.svelte.ts";
  import { closedByBack, layers } from "./back.svelte.ts";
  import { commands, runByKey, toolsOf } from "./commands.ts";
  import CommandDialog from "./parts/CommandDialog.svelte";
  import Dialog from "./parts/Dialog.svelte";
  import EquationList from "./parts/EquationList.svelte";
  import ExportDialog from "./parts/ExportDialog.svelte";
  import ExamplesDialog from "./parts/ExamplesDialog.svelte";
  import FormulaKeys from "./parts/FormulaKeys.svelte";
  import HelpDialog from "./parts/HelpDialog.svelte";
  import IconButton from "./parts/IconButton.svelte";
  import Inspector from "./parts/Inspector.svelte";
  import Line from "./parts/Line.svelte";
  import Places from "./parts/Places.svelte";
  import PlotView from "./parts/PlotView.svelte";
  import SpaceExport from "./parts/SpaceExport.svelte";
  import SpaceInspector from "./parts/SpaceInspector.svelte";
  import SpaceView from "./parts/SpaceView.svelte";
  import SettingsDialog from "./parts/SettingsDialog.svelte";
  import TileLegend from "./parts/TileLegend.svelte";
  import ShapePlay from "./parts/ShapePlay.svelte";
  import Tools from "./parts/Tools.svelte";
  import TopBar from "./parts/TopBar.svelte";
  import { lineOf } from "./line.ts";
  import { measureRoot } from "./formula/root.ts";
  import { hasMath } from "./formula/text.ts";
  import { Session } from "./session.svelte.ts";
  import { dataView } from "./data/view.ts";
  import { simulateView } from "./simulate/view.ts";
  import { isKeyboard } from "./parts/help.ts";
  import { shapeTitle } from "./project/space.ts";
  import { sectionName } from "./space/scene.ts";

  const session = new Session(createEngine());

  // Reads new texts and asks for plots.
  $effect(() => {
    void [session.project, session.draft, session.view, session.known, session.restless, session.tilesId];
    untrack(() => session.follow());
  });

  // Before the plot is drawn again, because it uses the same colours.
  $effect.pre(() => settings.apply());
  $effect.pre(() => settings.watchFont());

  $effect(() => {
    void session.project;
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

  /** An empty line between the picture and an empty sheet below it would only take the place of the picture. */
  const without = $derived((phone || layout === "upright") && session.notice === null && (own ? own.isEmpty(session) : session.entries.length === 0));

  let touch = $state(matchMedia("(pointer: coarse)").matches);
  let letters = $state(false);
  const typing = $derived(session.editing !== null || session.fieldOpen);
  const small = $derived(phone || layout === "flat");
  /** The keys for formulas take the place of the keyboard of the system on phones: fields do not call it, also before they are in use. */
  const quiet = $derived(small && touch && !letters);
  const keys = $derived(quiet && typing);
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
  // line, a tool, a box in the plot, a section that was switched on, a shape that turns by itself. Then it leaves the
  // application. What a file contains is not taken away.
  closedByBack(() => session.picture === "plane" && session.tool !== "select", () => session.useTool("select"));
  closedByBack(() => session.inSpace && session.spaceTool !== "turn", () => (session.spaceTool = "turn"));
  closedByBack(() => session.inSpace && session.sectionOpened && session.project.space.section !== null, () => session.toggleSection());
  closedByBack(() => session.inSpace && session.playing, () => (session.playing = false));
  closedByBack(() => session.picture === "simulate" && session.simulation.playing, () => (session.simulation.playing = false));
  closedByBack(() => session.shownTile !== null, () => (session.tile = null));
  closedByBack(
    () => typing,
    () => {
      (document.activeElement as HTMLElement | null)?.blur();
      if (session.editing !== null) session.leave(session.editing);
    },
  );
  onMount(() => system.takeBack(layers.back));
  onMount(() => void (hasMath() && measureRoot()));
  onMount(() => {
    // With a keyboard at hand the line is ready. On a phone its keys would cover the examples.
    if (session.blank && !matchMedia("(pointer: coarse)").matches) session.openDraft();
  });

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

  /** The key Done: the line is complete. */
  function done() {
    if (own === simulateView) return session.simulation.finish();
    const id = session.editing;
    if (id === null) return;
    session.fill(id);
    session.keep(id);
  }

  const detailsTitle = $derived.by(() => {
    if (session.inSpace && session.atSection && session.project.space.section) return `Section ${sectionName(session.project.space.section)}`;
    if (own) return own === dataView && session.laws.law === null ? "Data" : own.names.details;
    // The same entry as in the line and in the details themselves, and not a new line that is still empty.
    const e = session.subject;
    if (e === null) return "Details";
    return e.shape ? shapeTitle(e.shape) : `${session.inSpace ? "Surface" : "Equation"} ${session.numberOf(e.id)}`;
  });

  /** The details stand beside the picture, which stays in sight while they change it. Where it would be too narrow for that they lie over the page. */
  $effect.pre(() => void (session.detailsBeside = layout === "wide" || (layout === "tablet" && width / settings.textScale >= 1000)));
  /** The tools over the picture, on phones. */
  let over = $state<HTMLElement>();
  const tools = $derived(toolsOf(session));
  /** The button that opened the details is there on every one of these arrangements. */
  function closeDetails() {
    session.toggleDetails(false);
    document.querySelector<HTMLElement>('header [aria-label="Details"]')?.focus();
  }
</script>

<svelte:window
  bind:innerWidth={width}
  bind:innerHeight={height}
  onpointerdown={(e) => (touch = e.pointerType === "touch" || (e.pointerType !== "mouse" && touch))}
  onkeydowncapture={(e) => (session.keyboard ||= isKeyboard(e))}
  onkeydown={(e) => {
    if (!e.defaultPrevented && runByKey(session, e)) e.preventDefault();
  }}
  onpagehide={() => session.rest()}
  ononline={session.retry}
/>
<svelte:document onvisibilitychange={() => document.visibilityState === "hidden" && session.rest()} />

<div class={["app", layout, { keyed: tight, detailed: session.detailsInSight }]}>
  <TopBar {session} {layout} />
  <main class="work">
    <aside class="side list" aria-label={own?.names.sheet ?? "Equations and parameters"}>
      {#if own}<own.Sheet {session} {layout} {keys} />{:else}<EquationList {session} keys={quiet} />{/if}
    </aside>
    <section class="mid" aria-label={own?.names.picture ?? "Plot"}>
      <div class="stage">
        <div class="picture">
          {#if own}<own.View {session} {layout} {over} />{:else if session.inSpace}<SpaceView {session} {layout} />{:else}<PlotView {session} {layout} {over} />{/if}
        </div>
        <Tools commands={commands(session)} tools={tools.tools} few={tools.few} {small} bind:node={over} />
      </div>
      {#if without}<!-- Nothing. -->
      {:else if own?.Controls}
        <Line {session} {layout} content={own.line(session)}>{#snippet controls()}<own.Controls {session} {layout} />{/snippet}</Line>
      {:else if own}<Line {session} {layout} content={own.line(session)} />
      {:else}
        <Line {session} {layout} content={lineOf(session, layout === "wide")} aside={session.shapeShown ? play : undefined}>{#snippet legend()}<TileLegend {session} />{/snippet}</Line>
      {/if}
    </section>
    {#if session.detailsInSight}
      <aside class="side inspector" aria-label="Inspector">
        <div class="head"><h2 class="grow">{detailsTitle}</h2><IconButton icon="close" label="Close the details" onclick={closeDetails} /></div>
        {@render details()}
      </aside>
    {/if}
    {#if keys}<FormulaKeys system={own === simulateView} onletters={useLetters} ondone={done} />{/if}
  </main>
  {#if phone && !tight}<nav aria-label="Pictures"><Places {session} kind="tabs" /></nav>{/if}
</div>

{#if session.dialog === "export" && own}{#if own.Export}<own.Export {session} {layout} />{/if}
{:else if session.dialog === "export" && session.inSpace}<SpaceExport {session} {layout} />
{:else if session.dialog === "export"}<ExportDialog {session} {layout} />
{:else if session.dialog === "settings"}<SettingsDialog {session} />
{:else if session.dialog === "help"}<HelpDialog {session} />
{:else if session.dialog === "examples"}<ExamplesDialog {session} />
{:else if session.dialog === "commands"}<CommandDialog {session} />
{:else if session.dialog === "details"}
  <Dialog title={detailsTitle} kind="panel" onclose={() => (session.dialog = null)}>
    {@render details()}
  </Dialog>
{/if}

{#snippet details()}
  {#if own}<own.Details {session} />{:else if session.inSpace}<SpaceInspector {session} />{:else}<Inspector {session} />{/if}
{/snippet}
{#snippet play()}<ShapePlay {session} {small} />{/snippet}

<style>
  .app {
    position: relative;
    display: grid;
    grid-template: auto minmax(0, 1fr) auto / minmax(0, 1fr);
    height: calc(100% - var(--covered, 0px));
    padding: env(safe-area-inset-top) env(safe-area-inset-right) 0 env(safe-area-inset-left);
  }
  .work {
    display: grid;
    grid-template-columns: var(--side) minmax(0, 1fr);
    grid-template-rows: minmax(0, 1fr);
    min-height: 0;
  }
  .detailed .work {
    grid-template-columns: var(--side) minmax(0, 1fr) var(--side);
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
  .stage {
    container-type: inline-size;
    position: relative;
    flex: 1;
    display: flex;
    min-height: 0;
  }
  .picture {
    position: relative;
    flex: 1;
    display: flex;
    min-width: 0;
  }
  /* Upright: the picture across the whole width, the sheet below it. */
  .upright .work {
    grid-template: minmax(0, 56fr) minmax(0, 44fr) / minmax(0, 1fr);
  }
  .upright .mid {
    grid-row: 1;
    border-bottom: 1px solid var(--line);
  }
  .upright .list {
    grid-row: 2;
    border-right: 0;
  }
  /* Phones: the picture keeps two fifths of the window, the sheet takes what it needs and scrolls. */
  .phone .work {
    display: flex;
    flex-direction: column;
  }
  /* The sheet gives way first, down to one row, and only then the picture: where the line needs several rows. */
  .phone .mid {
    flex: 1 1 auto;
    border-bottom: 1px solid var(--line);
  }
  .phone .stage {
    flex: 1 1 max(100px, min(41vh, 100vh - var(--bar) - var(--line-h) - var(--nav) - 48px));
  }
  .phone .list {
    order: 2;
    flex: 0 100000 auto;
    min-height: 3.25rem;
    border-right: 0;
  }
  @media (max-height: 699px) {
    .phone .stage {
      flex-basis: max(100px, min(40vh, 100vh - var(--bar) - var(--line-h) - var(--nav) - 48px));
    }
  }
  .phone :global(.keys) {
    order: 3;
  }
  /* While one of the keyboards is open there is room for the picture and one equation. */
  .phone.keyed .mid {
    flex: 1;
    min-height: 0;
  }
  .phone.keyed .stage {
    flex: 1 0 min(100px, 16vh);
  }
  .phone.keyed .list {
    flex: none;
    min-height: 0;
    max-height: 45%;
  }
  .keyed .list :global(:is(.eq:not(.open), .cut, .new, .draw, .params, .examples)) {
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
