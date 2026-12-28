<script lang="ts">
  import { untrack } from "svelte";
  import { createEngine } from "#engine";
  import { settings } from "./appearance/settings.svelte.ts";
  import { runByKey } from "./commands.ts";
  import CommandDialog from "./parts/CommandDialog.svelte";
  import Dialog from "./parts/Dialog.svelte";
  import EquationList from "./parts/EquationList.svelte";
  import ExportDialog from "./parts/ExportDialog.svelte";
  import FirstStart from "./parts/FirstStart.svelte";
  import FormulaKeys from "./parts/FormulaKeys.svelte";
  import HelpDialog from "./parts/HelpDialog.svelte";
  import Icon from "./parts/Icon.svelte";
  import IconButton from "./parts/IconButton.svelte";
  import Inspector from "./parts/Inspector.svelte";
  import PlaceSwitch from "./parts/PlaceSwitch.svelte";
  import PlotView from "./parts/PlotView.svelte";
  import SpaceExport from "./parts/SpaceExport.svelte";
  import SpaceInspector from "./parts/SpaceInspector.svelte";
  import SpaceView from "./parts/SpaceView.svelte";
  import SettingsDialog from "./parts/SettingsDialog.svelte";
  import Statement from "./parts/Statement.svelte";
  import StatusLine from "./parts/StatusLine.svelte";
  import Toolbar from "./parts/Toolbar.svelte";
  import TopBar from "./parts/TopBar.svelte";
  import { Session } from "./session.svelte.ts";
  import { emptyShare } from "./plot/words.ts";
  import { shapeTitle } from "./project/space.ts";
  import { sectionName } from "./space/scene.ts";
  import { axisOf } from "./space/section.ts";

  const session = new Session(createEngine());

  // Reads new texts and asks for plots.
  $effect(() => {
    void [session.project, session.draft, session.view, session.known, session.start, session.restless];
    untrack(() => session.follow());
  });

  // Before the plot is drawn again, because it uses the same colours.
  $effect.pre(() => settings.apply());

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
    const [w, h] = [width / settings.choices.textSize, height / settings.choices.textSize];
    if (w >= 1200) return "wide";
    if (h < 500 && w >= 560) return "flat";
    if (w >= 900) return "tablet";
    return w >= 700 ? "upright" : "phone";
  });
  $effect.pre(() => {
    document.documentElement.dataset.layout = layout;
  });
  const phone = $derived(layout === "phone");

  let touch = $state(matchMedia("(pointer: coarse)").matches);
  let letters = $state(false);
  /** The field of the first page is in use. */
  let firstField = $state(false);
  /** The keys for formulas take the place of the keyboard of the system on phones. */
  const typing = $derived(session.start ? firstField : session.editing !== null);
  const keys = $derived((phone || layout === "flat") && touch && typing && !letters);
  $effect(() => {
    if (!typing) letters = false;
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

  const detailsTitle = $derived.by(() => {
    if (session.inSpace && session.atSection && session.project.space.section) return `Section ${sectionName(session.project.space.section)}`;
    if (session.selected === null) return "Details";
    const e = session.equation(session.selected);
    return e?.shape ? shapeTitle(e.shape) : `${session.inSpace ? "Surface" : "Equation"} ${session.numberOf(session.selected)}`;
  });

  /**
   * Height of the statement below the picture on phones and tablets. It holds the longest one so far, so that the picture does not
   * change its size with every sentence, but no word is cut off.
   */
  let sayHeight = $state(0);
  let saying = "";
  function saidIn(node: HTMLElement) {
    const observer = new ResizeObserver(() => {
      const arrangement = [innerWidth, settings.choices.textSize, session.project.place, session.start].join();
      const height = node.scrollHeight;
      sayHeight = arrangement === saying ? Math.max(sayHeight, height) : height;
      saying = arrangement;
    });
    observer.observe(node);
    return () => observer.disconnect();
  }

  const told = $derived(session.tiles && { number: session.tiles.number, share: emptyShare(session.tiles.result), hatched: session.tiles.result.undefinedTiles > 0 });
</script>

<svelte:window
  bind:innerWidth={width}
  bind:innerHeight={height}
  onpointerdown={(e) => (touch = e.pointerType === "touch" || (e.pointerType !== "mouse" && touch))}
  onkeydown={(e) => {
    if (!e.defaultPrevented && runByKey(session, e)) e.preventDefault();
  }}
  onpagehide={() => session.autosave()}
/>

<div class={["app", layout, { keyed: keys }]}>
  <TopBar {session} {layout} />
  {#if session.start}
    <div class="first">
      <FirstStart {session} {layout} {keys} onfield={(open) => (firstField = open)} />
      {#if keys}<FormulaKeys onletters={useLetters} />{/if}
    </div>
  {:else}
    <main class="work">
      <aside class="side list" aria-label="Equations and parameters">
        {#if layout === "flat" && !keys}<div class="places"><PlaceSwitch {session} /></div>{/if}
        <EquationList {session} {keys} />
      </aside>
      <section class="mid" aria-label="Plot">
        {#if !phone && layout !== "flat"}<Toolbar {session} {layout} />{/if}
        {#if phone && !keys}
          <div class="places">
            <PlaceSwitch {session} />
            {#if session.inSpace && !session.shapeShown}
              <IconButton icon="section" label="Section plane" pressed={session.project.space.section !== null} onclick={() => session.toggleSection()} />
            {/if}
          </div>
        {/if}
        {#if session.inSpace}<SpaceView {session} {layout} />{:else}<PlotView {session} {layout} />{/if}
        {#if layout === "wide"}
          <StatusLine {session} />
        {:else if layout === "tablet"}
          <div class="strip" style:height={session.inSpace && sayHeight > 0 ? `max(5rem, ${sayHeight + 17}px)` : undefined}>
            <div class="grow" {@attach saidIn}><Statement {session} short /></div>
            {#if session.busy}
              <button type="button" class="btn" onclick={() => session.stop()}><Icon name="stop" />Stop</button>
            {:else if session.inSpace && session.atSection && session.selected !== null && axisOf(session.project.space.section ?? { normal: [1, 1, 1] }) === 2}
              <button type="button" class="btn" onclick={() => session.openInPlane(session.selected!)}><Icon name="graph" />Open in the plane</button>
            {:else}
              <span class="row m"><Icon name="device" />This device</span>
            {/if}
            <button type="button" class="btn" onclick={() => (session.dialog = "details")}><Icon name="info" />Details</button>
          </div>
        {:else if (phone || layout === "flat") && !keys}
          <div class={["told", { free: session.inSpace }]} data-test="told" style:height={session.inSpace && sayHeight > 0 ? `${sayHeight + 14}px` : undefined}>
            {#if session.inSpace && !session.busy}
              <div class="grow" {@attach saidIn}><Statement {session} short /></div>
              <IconButton icon="info" label="Details" onclick={() => (session.dialog = "details")} />
            {:else if session.inSpace}
              <Icon name="info" />
              <p class="grow"><b>Computing, {Math.round(100 * session.space.progress)} %.</b></p>
              <button type="button" class="btn" onclick={() => session.stop()}>Stop</button>
            {:else if session.tool === "trace"}
              <Icon name="trace" />
              <p class="grow">Drag along the selected curve.</p>
              <button type="button" class="btn" onclick={() => session.useTool("select")}>Done</button>
            {:else if session.tool === "zoom"}
              <Icon name="zoomwindow" />
              <p class="grow">Draw a rectangle.</p>
              <button type="button" class="btn" onclick={() => session.useTool("select")}>Cancel</button>
            {:else if session.busy}
              <Icon name="info" />
              <p class="grow"><b>{session.searching ? "Searching for the whole curve." : "Plotting."}</b>{#if session.former}{" "}A dotted line is a former curve.{/if}</p>
              <button type="button" class="btn" onclick={() => session.stop()}>Stop</button>
            {:else}
              <!-- One button for all of these, so that a tap is not lost when the words change. -->
              {#if session.former}
                <span class="dots"></span>
                <p class="grow">{session.former}</p>
              {:else if told && !session.restless}
                <span class="green"><Icon name="enclosed" /></span>
                <p class="grow"><b>Tinted: no point of equation {told.number}.</b> {told.share} of this view is empty.{#if told.hatched}{" "}Hatched: no value.{/if}</p>
              {:else}
                <div class="grow"><Statement {session} short /></div>
              {/if}
              <IconButton icon="info" label="Details" onclick={() => (session.dialog = "details")} />
            {/if}
          </div>
        {/if}
      </section>
      {#if layout === "wide" || layout === "upright"}
        <aside class="side inspector" aria-label="Inspector">{#if session.inSpace}<SpaceInspector {session} />{:else}<Inspector {session} />{/if}</aside>
      {/if}
      {#if keys}<FormulaKeys onletters={useLetters} ondone={() => session.editing !== null && session.keep(session.editing)} />{/if}
    </main>
  {/if}

  {#if session.notice}
    <div class={["notice", { wrong: session.notice.wrong }]} role="status" data-test="notice">
      <div class="grow">
        <p>{session.notice.text}</p>
        {#each session.notice.lines ?? [] as line (line)}<p class="s">{line}</p>{/each}
      </div>
      {#if session.notice.undo}<button type="button" class="btn" onclick={() => session.undo()}>Undo</button>{/if}
      <IconButton icon="close" label="Close the message" onclick={() => (session.notice = null)} />
    </div>
  {/if}
</div>

{#if session.dialog === "export" && session.inSpace}<SpaceExport {session} {layout} />
{:else if session.dialog === "export"}<ExportDialog {session} {layout} />
{:else if session.dialog === "settings"}<SettingsDialog {session} />
{:else if session.dialog === "help"}<HelpDialog {session} />
{:else if session.dialog === "commands"}<CommandDialog {session} />
{:else if session.dialog === "details"}
  <Dialog title={detailsTitle} kind="panel" onclose={() => (session.dialog = null)}>
    {#if session.inSpace}<SpaceInspector {session} headed={false} />{:else}<Inspector {session} headed={false} />{/if}
  </Dialog>
{/if}

<style>
  .app {
    position: relative;
    display: grid;
    grid-template: auto minmax(0, 1fr) / minmax(0, 1fr);
    height: 100%;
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
  .strip {
    display: flex;
    align-items: center;
    gap: 20px;
    /* A fixed height: if the words changed it, the plot would get another size with every sentence. */
    height: 5rem;
    flex: none;
    overflow: auto;
    padding: 8px 16px;
    background: var(--panel);
    border-top: 1px solid var(--line);
  }
  .told {
    display: flex;
    align-items: center;
    gap: 10px;
    height: 4.25rem;
    flex: none;
    overflow: auto;
    scrollbar-width: none;
    padding: 4px 4px 4px 14px;
    background: var(--panel);
    border-top: 1px solid var(--line);
    font-size: 0.875rem;
    line-height: 1.3;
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
  .told :global(.say),
  .strip :global(.say) {
    gap: 0 10px;
  }
  .told .btn {
    margin-right: 8px;
  }
  /* Margins in place of centring, which would push the first line of a long text out of reach above the edge. */
  .strip,
  .told {
    align-items: flex-start;
  }
  .strip > :global(*),
  .told > :global(*) {
    margin-block: auto;
  }
  .strip {
    max-height: 42vh;
  }
  .told.free {
    min-height: 5.5rem;
    max-height: 42vh;
  }
  .dots {
    width: 1.5rem;
    border-top: 3px dotted var(--ink3);
  }
  .green {
    color: var(--enclosed);
  }
  .notice {
    position: absolute;
    z-index: 10;
    left: 50%;
    bottom: calc(2.5rem + env(safe-area-inset-bottom));
    transform: translateX(-50%);
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: flex-end;
    gap: 6px 12px;
    width: max-content;
    max-width: min(36rem, calc(100% - 24px));
    padding: 6px 6px 6px 14px;
    background: var(--raised);
    border: 1px solid var(--ink);
    border-radius: var(--r);
  }
  /* Not over the keys, which are needed at this moment. */
  .keyed .notice {
    top: calc(4rem + env(safe-area-inset-top));
    bottom: auto;
  }
  .notice > .grow {
    flex: 1 1 12rem;
    overflow-wrap: break-word;
  }
  .notice.wrong {
    border-color: var(--bad);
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
  /* The plot takes what the list leaves, and never less than two fifths of the window. */
  .phone .mid {
    flex: 1 0 auto;
    border-bottom: 1px solid var(--line);
  }
  .phone .mid > :global(.plot) {
    flex: 1 0 max(180px, min(41vh, 100vh - 424px));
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
  /* While the keys are open there is room for the picture and one equation. */
  .phone.keyed .mid {
    flex: 1;
    min-height: 0;
  }
  .phone.keyed .mid > :global(.plot) {
    flex: 1;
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
