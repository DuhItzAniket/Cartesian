<script lang="ts">
  import type { Snippet } from "svelte";
  import { closedByBack } from "../back.svelte.ts";
  import IconButton from "./IconButton.svelte";

  interface Props {
    title: string;
    /** `panel` stands at the right border, `page` takes most of the window. */
    kind?: "small" | "medium" | "tall" | "panel" | "page";
    onclose: () => void;
    children: Snippet;
    footer?: Snippet;
  }
  let { title, kind = "small", onclose, children, footer }: Props = $props();
  let dialog: HTMLDialogElement;
  let onBackdrop = false;
  closedByBack(() => true, () => onclose());

  $effect(() => {
    const before = document.activeElement as HTMLElement | null;
    dialog.showModal();
    return () => {
      dialog.close();
      // The browser gives the focus back only while the dialog is a part of the page. What was opened after it keeps it.
      if (document.activeElement === document.body && before?.isConnected) before.focus();
    };
  });
</script>

<!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_noninteractive_element_interactions -->
<dialog
  bind:this={dialog}
  class={kind}
  aria-labelledby="dialog-title"
  oncancel={(e) => {
    e.preventDefault();
    onclose();
  }}
  onpointerdown={(e) => (onBackdrop = e.target === dialog)}
  onclick={(e) => e.target === dialog && onBackdrop && onclose()}
>
  <div class="box">
    <header>
      <h1 id="dialog-title" class="grow">{title}</h1>
      <IconButton icon="close" label="Close" onclick={onclose} />
    </header>
    <div class="body">{@render children()}</div>
    {#if footer}<footer>{@render footer()}</footer>{/if}
  </div>
</dialog>

<style>
  dialog {
    border: 1px solid var(--edge);
    border-radius: 6px;
    background: var(--panel);
    color: var(--ink);
    padding: 0;
    margin: auto;
    /* Free of a cutout at either side, so that the window stays in the middle. */
    --wide: calc(100vw - 32px - 2 * max(env(safe-area-inset-left), env(safe-area-inset-right)));
    --high: calc(100vh - 32px - 2 * max(env(safe-area-inset-top), env(safe-area-inset-bottom)));
    width: min(34rem, var(--wide));
    max-width: none;
    max-height: var(--high);
    overflow: hidden;
  }
  dialog::backdrop {
    background: var(--ink);
    opacity: 0.38;
  }
  :global([data-mode="dark"]) dialog::backdrop {
    background: var(--sunk);
    opacity: 0.7;
  }
  .medium {
    width: min(48rem, var(--wide));
    height: min(33rem, var(--high));
  }
  .tall {
    width: min(48rem, var(--wide));
    height: min(40rem, var(--high));
  }
  .page {
    width: min(70rem, var(--wide));
    height: min(50rem, var(--high));
  }
  .panel {
    margin: 0 0 0 auto;
    height: 100vh;
    height: 100dvh;
    max-height: none;
    width: min(calc(22rem + env(safe-area-inset-right)), 100vw);
    padding: env(safe-area-inset-top) env(safe-area-inset-right) env(safe-area-inset-bottom) 0;
    border-width: 0 0 0 1px;
    border-radius: 0;
  }
  .box {
    display: flex;
    flex-direction: column;
    height: 100%;
    max-height: inherit;
  }
  header {
    display: flex;
    align-items: center;
    flex: none;
    min-height: 3.25rem;
    padding: 0 10px 0 20px;
    border-bottom: 1px solid var(--line);
  }
  :is(.medium, .tall, .page) header {
    padding-left: 24px;
  }
  h1 {
    font-size: 1.125rem;
  }
  .body {
    flex: 1;
    min-height: 0;
    overflow: auto;
    display: flex;
    flex-direction: column;
  }
  footer {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: flex-end;
    gap: 8px 12px;
    flex: none;
    padding: 12px 20px;
    border-top: 1px solid var(--line);
  }
  :is(.medium, .tall, .page) footer {
    padding: 12px 24px;
  }
  :global([data-layout="phone"]) dialog {
    margin: 0;
    width: 100vw;
    height: 100vh;
    height: calc(100dvh - var(--covered, 0px));
    max-height: none;
    padding: 0;
    border: 0;
    border-radius: 0;
  }
  :global([data-layout="phone"]) .box {
    padding-top: env(safe-area-inset-top);
    padding-bottom: env(safe-area-inset-bottom);
  }
  :global([data-layout="phone"]) header {
    padding: 0 4px 0 16px;
  }
  :global([data-layout="phone"]) footer {
    padding: 12px 16px;
  }
</style>
