<script lang="ts">
  import type { Snippet } from "svelte";
  import { settings } from "../appearance/settings.svelte.ts";
  import Dialog from "./Dialog.svelte";
  import Icon from "./Icon.svelte";

  interface Props {
    title: string;
    layout: string;
    /** The preview, in the units of the page, for the room that there is. */
    desk: Snippet<[room: { readonly width: number; readonly height: number }]>;
    /** Rows of a name (class `name`) and a control; class `whole` takes both columns. */
    options: Snippet;
    /** What is about to be saved has this limit, or cannot be saved yet. */
    status: string;
    problem: string;
    /** The caption, if there is one: folded, because it is long and seldom changed. */
    caption?: string;
    oncaption?: (text: string) => void;
    /** The name of the button. */
    button: string;
    disabled: boolean;
    onsave: () => void;
    onclose: () => void;
  }
  let { title, layout, desk, options, status, problem, caption, oncaption, button, disabled, onsave, onclose }: Props = $props();
  let width = $state(0);
  let height = $state(0);
  let open = $state(false);
  const above = $derived(layout === "phone" || layout === "upright");
  /** Beside the options the preview has to fit into the height as well, with its border and the line below it. */
  const room = $derived({
    width: Math.min(width - 56, layout === "phone" ? 260 : 560),
    height: layout === "phone" ? 240 : above ? 520 : Math.max(60, Math.min(520, height - 110)),
  });

  /** The field is as high as its text, so that it needs no scrollbar beside the one of the options. */
  function whole(field: HTMLTextAreaElement) {
    void [caption, width, settings.textScale];
    field.style.height = "0";
    field.style.height = `${field.scrollHeight + field.offsetHeight - field.clientHeight}px`;
  }
</script>

<Dialog {title} kind="page" {onclose}>
  <div class="columns">
    <div class="desk" bind:clientWidth={width} bind:clientHeight={height}>{#if width > 0}{@render desk(room)}{/if}</div>
    <!-- svelte-ignore a11y_no_noninteractive_tabindex -->
    <div class="options" tabindex="0" role="group" aria-label="Choices for the export">
      <div class="form">
        {@render options()}
        {#if caption !== undefined}
          <details class="whole" bind:open>
            <summary><Icon name="right" />Caption</summary>
            {#if open}<textarea class="field" aria-label="Caption" value={caption} {@attach whole} oninput={(e) => oncaption?.(e.currentTarget.value)}></textarea>{/if}
          </details>
        {/if}
      </div>
    </div>
  </div>
  {#snippet footer()}
    <span class="grow s m status" role="status">{#if problem}<b class="bad">{problem}</b>{:else}{status}{/if}</span>
    <button type="button" class="btn primary" {disabled} onclick={onsave}>{button}</button>
  {/snippet}
</Dialog>

<style>
  .columns {
    flex: 1;
    display: grid;
    grid-template: minmax(0, 1fr) / minmax(0, 1fr) 26rem;
    min-height: 0;
  }
  .desk {
    display: grid;
    grid-template-columns: minmax(0, 1fr);
    place-items: center;
    align-content: center;
    gap: 12px;
    min-width: 0;
    padding: 16px 0;
    overflow: hidden;
    background: var(--sunk);
    border-right: 1px solid var(--line);
  }
  .options {
    container-type: inline-size;
    overflow: auto;
    background: var(--paper);
    scrollbar-width: thin;
    scrollbar-color: var(--edge) transparent;
  }
  .options:focus-visible {
    outline-offset: -2px;
  }
  .form {
    display: grid;
    grid-template-columns: 5rem minmax(0, 1fr);
    align-items: center;
    justify-items: start;
    gap: 14px 16px;
    padding: 20px 24px;
  }
  .form :global(.name) {
    color: var(--ink2);
  }
  .form :global(.top) {
    align-self: start;
    line-height: calc(var(--ctl) + 2px);
  }
  .form :global(.whole) {
    grid-column: 1 / -1;
    justify-self: stretch;
    min-width: 0;
  }
  .form :global(.two) {
    justify-self: stretch;
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 0 10px;
  }
  .form :global(select.field) {
    width: auto;
    min-width: 7rem;
  }
  .form :global(.seg > button) {
    padding: 0 0.75rem;
  }
  summary {
    width: fit-content;
    padding-right: 8px;
  }
  summary :global(svg) {
    margin-left: -6px;
  }
  textarea {
    display: block;
    margin-top: 4px;
    padding: 7px 10px;
    font-size: var(--fs-s);
    line-height: 1.38;
    resize: none;
    overflow: hidden;
  }
  .status {
    min-width: min(12rem, 100%);
  }
  .bad {
    color: var(--bad);
  }
  :global(:is([data-layout="upright"], [data-layout="phone"])) .columns {
    display: block;
    overflow: auto;
    background: var(--paper);
  }
  :global(:is([data-layout="upright"], [data-layout="phone"])) .desk {
    padding: 10px 0 8px;
    gap: 6px;
    border-right: 0;
    border-bottom: 1px solid var(--line);
  }
  :global(:is([data-layout="upright"], [data-layout="phone"])) .options {
    overflow: visible;
  }
  :global([data-layout="phone"]) .form {
    grid-template-columns: 4.75rem minmax(0, 1fr);
    gap: 10px 12px;
    padding: 12px 16px;
  }
  /* With large text on a phone every name stands above its control. */
  @container (max-width: 17rem) {
    .form.form {
      grid-template-columns: minmax(0, 1fr);
      gap: 6px;
    }
    .form.form :global(.two) {
      grid-template-columns: 1fr;
    }
    .form.form > :global(.name:not(:first-child)) {
      margin-top: 10px;
    }
  }
</style>
