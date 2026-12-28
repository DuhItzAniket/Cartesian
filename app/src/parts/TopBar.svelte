<script lang="ts">
  import { settings } from "../appearance/settings.svelte.ts";
  import { closedByBack } from "../back.svelte.ts";
  import { commands, keyText } from "../commands.ts";
  import type { Session } from "../session.svelte.ts";
  import Icon from "./Icon.svelte";
  import IconButton from "./IconButton.svelte";
  import Logo from "./Logo.svelte";
  import Menu, { type MenuItem } from "./Menu.svelte";

  let { session, layout }: { session: Session; layout: string } = $props();
  const small = $derived(layout === "phone" || layout === "flat");
  let renaming = $state(false);
  closedByBack(() => renaming, () => (document.activeElement as HTMLElement | null)?.blur());

  const all = $derived(commands(session));
  const item = (label: string, more: Partial<MenuItem> = {}): MenuItem => {
    const c = all.find((x) => x.label === label)!;
    return { label, icon: c.icon, note: c.keys && !small ? keyText(c.keys) : undefined, disabled: c.disabled, action: c.run, ...more };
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
    item("New project"),
    item(all[1].label),
    item("Open file"),
    item("Save project"),
    item("Save project under another name"),
    { label: "Rename", apart: true, disabled: session.start, action: () => (renaming = true) },
    ...recent,
  ]);
  const phoneItems = $derived<MenuItem[]>(
    all.filter((c) => !c.minor && !c.file).map((c) => ({ label: c.label, icon: c.icon, disabled: c.disabled, checked: c.checked, apart: c.apart, action: c.run })),
  );
  const unsaved = $derived(!session.start && session.unsaved);
  const title = $derived(session.start ? "Untitled" : session.project.title);
</script>

<header class="top">
  <Logo choice={settings.choices.logo} />
  {#if !small}<span class="name">Cartesian</span>{/if}
  <div class="doc">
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
        {#if unsaved}{#if small}<span class="hidden-text">, not saved</span><span aria-hidden="true">*</span>{:else}<span class="q s" data-test="unsaved">not saved</span>{/if}{/if}
        <Icon name="down" />
      </Menu>
    {/if}
  </div>
  <span class="grow"></span>
  {#if !small}
    <button type="button" class={["btn cmd", { icon: layout !== "wide" }]} title="Commands ({keyText('Mod+K')})" aria-label={layout === "wide" ? undefined : "Commands"} onclick={() => (session.dialog = "commands")}>
      <Icon name="search" />
      {#if layout === "wide"}<span>Commands</span><span class="kbd">{keyText("Mod+K")}</span>{/if}
    </button>
  {/if}
  <IconButton icon="undo" label="Undo" shortcut={keyText("Mod+Z")} disabled={session.start || !session.canUndo} onclick={() => session.undo()} />
  {#if small}
    <Menu label="More" items={phoneItems} />
  {:else}
    <IconButton icon="redo" label="Redo" shortcut={keyText("Mod+Shift+Z")} disabled={session.start || !session.canRedo} onclick={() => session.redo()} />
    <IconButton icon="export" label="Export figure" shortcut={keyText("Mod+E")} disabled={session.start || session.project.equations.length === 0} onclick={() => (session.dialog = "export")} />
    <IconButton icon="help" label="Help" shortcut="F1" onclick={() => (session.dialog = "help")} />
    <IconButton icon="settings" label="Settings" shortcut={keyText("Mod+,")} onclick={() => (session.dialog = "settings")} />
  {/if}
</header>

<style>
  .top {
    position: relative;
    display: flex;
    align-items: center;
    gap: 4px;
    min-height: max(48px, 2.25rem);
    padding: 0 8px 0 12px;
    border-bottom: 1px solid var(--line);
    background: var(--panel);
  }
  .name {
    font-weight: 600;
    margin-left: 6px;
  }
  .doc {
    /* In the middle without a transform, which would move the menu as well. */
    position: absolute;
    left: 33%;
    right: 33%;
    display: flex;
    justify-content: center;
    pointer-events: none;
  }
  .doc > :global(*) {
    pointer-events: auto;
  }
  .doc :global(.btn) {
    max-width: 100%;
  }
  .title {
    min-width: 0;
    font-weight: 600;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .cmd {
    margin-right: 4px;
    color: var(--ink2);
  }
  .cmd:not(.icon) {
    width: 12.9rem;
    justify-content: flex-start;
  }
  .cmd.icon {
    border-color: transparent;
    background: none;
  }
  .kbd {
    margin-left: auto;
    font-size: var(--fs-s);
    color: var(--ink3);
  }
  :global(:is([data-layout="phone"], [data-layout="flat"])) .top {
    padding: 0 4px 0 12px;
  }
  :global(:is([data-layout="phone"], [data-layout="flat"])) .doc {
    position: static;
    justify-content: flex-start;
    flex: 1 1 auto;
    min-width: 0;
  }
  :global(:is([data-layout="phone"], [data-layout="flat"])) .grow {
    display: none;
  }
</style>
