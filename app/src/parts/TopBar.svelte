<script lang="ts">
  import { closedByBack } from "../back.svelte.ts";
  import { commands, inBar, keyText, moreItems } from "../commands.ts";
  import type { Session } from "../session.svelte.ts";
  import { keepFocus } from "./focus.ts";
import Icon from "./Icon.svelte";
  import IconButton from "./IconButton.svelte";
  import Logo from "./Logo.svelte";
  import Menu, { type MenuItem } from "./Menu.svelte";
  import Places from "./Places.svelte";

  let { session, layout }: { session: Session; layout: string } = $props();
  const small = $derived(layout === "phone" || layout === "flat");
  let renaming = $state(false);
  let right: HTMLDivElement;
  closedByBack(() => renaming, () => (document.activeElement as HTMLElement | null)?.blur());

  const all = $derived(commands(session));
  const buttons = $derived(inBar(layout).map((id) => all.find((c) => c.id === id)!));
  const item = (id: string, more: Partial<MenuItem> = {}): MenuItem => {
    const c = all.find((x) => x.id === id)!;
    return { label: c.label, icon: c.icon, note: c.keys && !small ? keyText(c.keys) : undefined, disabled: c.disabled, action: c.run, ...more };
  };
  const recent = $derived<MenuItem[]>(
    session.recent.map((r, i) => ({
      label: r.name.replace(/\.cartesian$/, ""),
      note: new Date(r.time).toLocaleDateString(undefined, { day: "numeric", month: "short" }),
      apart: i === 0,
      action: () => session.openRecent(r),
    })),
  );
  const fileItems = $derived<MenuItem[]>([
    item("new-project"),
    item("examples"),
    item("open-file"),
    item("save-project"),
    item("save-project-as"),
    { label: "Rename", apart: true, action: () => (renaming = true) },
    ...recent,
  ]);
  const { title } = $derived(session.project);
</script>

<header class="top">
  <div class="left">
    <Logo />
    <h1 class="hidden-text">Cartesian: {title}</h1>
    {#if renaming}
      <!-- svelte-ignore a11y_autofocus -->
      <input
        class="field"
        aria-label="Title of the project"
        value={session.project.title}
        maxlength="120"
        autofocus
        onfocus={(e) => e.currentTarget.select()}
        onkeydown={(e) => {
          if (e.key === "Escape") e.currentTarget.value = session.project.title;
          if (e.key === "Enter" || e.key === "Escape") e.currentTarget.blur();
        }}
        onblur={(e) => {
          const text = e.currentTarget.value.trim() || "Untitled";
          if (text !== session.project.title) session.change({ ...session.project, title: text });
          renaming = false;
        }}
      />
    {:else}
      <Menu label="Project {title}" items={fileItems} align="left">
        <span class="hidden-text">Project</span><span class="title">{title}</span>
        {#if session.unsaved}<span class="dot" data-test="unsaved"><span class="hidden-text">, not saved</span></span>{/if}
        <span class="q"><Icon name="down" size={16} /></span>
      </Menu>
    {/if}
  </div>
  {#if layout !== "phone"}<Places {session} kind={layout === "flat" ? "signs" : "bar"} />{/if}
  <div class="right" bind:this={right}>
    {#each buttons as c (c.id)}
      <IconButton icon={c.icon!} label={c.label} shortcut={c.keys && !small ? keyText(c.keys) : undefined} pressed={c.checked} disabled={c.disabled} onclick={() => void keepFocus(c.run, () => right.querySelector<HTMLElement>(".btn:not(:disabled)"))} />
    {/each}
    <Menu label="More" items={moreItems(session, layout)} />
  </div>
</header>

<style>
  /* The tabs stay in the middle, however long the name is. */
  .top {
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto minmax(0, 1fr);
    align-items: center;
    min-height: var(--bar);
    padding: 0 8px 0 12px;
    border-bottom: 1px solid var(--line);
    background: var(--panel);
  }
  .left,
  .right {
    display: flex;
    align-items: center;
    gap: 2px;
    min-width: 0;
  }
  .right {
    grid-column: 3;
    justify-content: flex-end;
  }
  .left > :global(.btn) {
    min-width: 0;
    padding: 0 6px 0 8px;
  }
  .field {
    margin-left: 6px;
    max-width: 20rem;
  }
  .title {
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .dot {
    flex: none;
    width: 6px;
    height: 6px;
    border-radius: 50%;
    background: var(--ink);
  }
  .q {
    flex: none;
  }
  :global(:is([data-layout="phone"], [data-layout="flat"])) .top {
    padding: 0 4px 0 12px;
  }
  :global([data-layout="phone"]) .top {
    grid-template-columns: minmax(0, 1fr) auto auto;
  }
</style>
