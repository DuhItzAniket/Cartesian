<script lang="ts">
  import { untrack } from "svelte";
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
  import Icon from "./parts/Icon.svelte";
  import IconButton from "./parts/IconButton.svelte";
  import Inspector from "./parts/Inspector.svelte";
  import PlotView from "./parts/PlotView.svelte";
  import SettingsDialog from "./parts/SettingsDialog.svelte";
  import Statement from "./parts/Statement.svelte";
  import StatusLine from "./parts/StatusLine.svelte";
  import Toolbar from "./parts/Toolbar.svelte";
  import TopBar from "./parts/TopBar.svelte";
  import { Session } from "./session.svelte.ts";
  import { emptyShare } from "./plot/words.ts";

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
  // line, a tool, a box in the plot, the first page over a project. Then it leaves the application.
  closedByBack(() => session.start && session.project.equations.length > 0, () => (session.start = false));
  closedByBack(() => !session.start && session.tool !== "select", () => session.useTool("select"));
  closedByBack(() => session.shownTile !== null, () => (session.tile = null));
  closedByBack(
    () => typing,
    () => {
      (document.activeElement as HTMLElement | null)?.blur();
      if (session.editing !== null) session.leave(session.editing);
    },
  );
  const listens = $derived(layers.any);
  $effect(() => system.takeBack(listens ? layers.back : null));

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

  /**
   * The view in words, if curves leave no room for numbers at the axes. In the line below the plot it takes the place of
   * the empty share, which the details name as well.
   */
  const unscaled = $derived(session.unscaled && session.ends ? `x from ${session.ends.x.join(" to ")}, y from ${session.ends.y.join(" to ")}` : null);
  const told = $derived(session.tiles && { number: session.tiles.number, share: emptyShare(session.tiles.result), hatched: session.tiles.result.undefinedTiles > 0 });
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
      <aside class="side list" aria-label="Equations and parameters">
        <EquationList {session} {keys} />
      </aside>
      <section class="mid" aria-label="Plot">
        {#if !small}<Toolbar {session} {layout} />{/if}
        <PlotView {session} {layout} />
        {#if layout === "wide"}
          <StatusLine {session} />
        {:else if layout === "tablet"}
          <div class="strip">
            <div class="grow"><Statement {session} short view={unscaled} /></div>
            {#if session.busy}
              <button type="button" class="btn" onclick={() => session.stop()}><Icon name="stop" />Stop</button>
            {:else}
              <span class="row m" title={session.engine.place}><Icon name="device" /><span class={{ "hidden-text": width / settings.textScale < 1040 }}>This device</span></span>
            {/if}
            <button type="button" class="btn" onclick={() => (session.dialog = "details")}><Icon name="info" />Details</button>
          </div>
        {:else if small && !tight}
          <div class="told" data-test="told">
            {#if session.tool === "trace"}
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
              {:else if told && !session.changing}
                <span class="green"><Icon name="enclosed" /></span>
                <p class="grow"><b>Tinted: no point of equation {told.number}.</b> {#if unscaled}<span data-test="view">{unscaled}.</span>{:else}{told.share} of this view is empty.{/if}{#if told.hatched}{" "}Hatched: no value.{/if}</p>
              {:else}
                <div class="grow"><Statement {session} short view={unscaled} /></div>
              {/if}
              <IconButton icon="info" label="Details" onclick={() => (session.dialog = "details")} />
            {/if}
          </div>
        {/if}
      </section>
      {#if layout === "wide" || layout === "upright"}
        <aside class="side inspector" aria-label="Inspector"><Inspector {session} /></aside>
      {/if}
      {#if keys}<FormulaKeys onletters={useLetters} />{/if}
    </main>
  {/if}

  {#if session.notice}
    <div class={["notice", { wrong: session.notice.wrong }]} role="status" data-test="notice">
      <div class="grow">
        <p>{session.notice.text}</p>
        {#each session.notice.lines ?? [] as line, i (i)}<p class="s">{line}</p>{/each}
      </div>
      {#if session.notice.undoTo}<button type="button" class="btn" onclick={() => session.undoTo(session.notice!.undoTo!)}>Undo</button>{/if}
      <IconButton icon="close" label="Close the message" onclick={() => (session.notice = null)} />
    </div>
  {/if}
</div>

{#if session.dialog === "export"}<ExportDialog {session} {layout} />
{:else if session.dialog === "settings"}<SettingsDialog {session} />
{:else if session.dialog === "help"}<HelpDialog {session} />
{:else if session.dialog === "commands"}<CommandDialog {session} />
{:else if session.dialog === "details"}
  <Dialog title={session.selected === null ? "Details" : `Equation ${session.numberOf(session.selected)}`} kind="panel" onclose={() => (session.dialog = null)}>
    <Inspector {session} headed={false} />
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
  .told .btn {
    margin-right: 8px;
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
    align-items: center;
    gap: 12px;
    width: max-content;
    max-width: min(36rem, calc(100% - 24px));
    padding: 6px 6px 6px 14px;
    background: var(--raised);
    border: 1px solid var(--ink);
    border-radius: var(--r);
    overflow-wrap: anywhere;
  }
  /* The keys for formulas lie at the lower border. */
  .keyed > .notice {
    top: calc(max(48px, 2.25rem) + 8px + env(safe-area-inset-top));
    bottom: auto;
  }
  /* On a phone on its side the list with the open line is on the left. The message stays over the plot. */
  .flat > .notice {
    left: auto;
    right: calc(12px + env(safe-area-inset-right));
    transform: none;
    max-width: calc(min(60%, 100% - 16rem) - 24px);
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
  .phone .list :global(.head),
  .phone .list :global(#parameters) {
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
