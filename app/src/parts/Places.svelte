<script lang="ts">
  import { openPictures, pictureIcons, pictureNames } from "../pictures.ts";
  import type { Picture } from "../project/project.ts";
  import type { Session } from "../session.svelte.ts";
  import Icon from "./Icon.svelte";

  interface Props {
    session: Session;
    /** In the bar, in the bar without words, or at the lower border of a phone. */
    kind: "bar" | "signs" | "tabs";
  }
  /** The pictures of the project. A dot says that there is something in one that is not open. */
  let { session, kind }: Props = $props();
  let group: HTMLDivElement;
  const amount = (picture: Picture) => (picture === session.picture ? 0 : session.countIn(picture));
  const note = (picture: Picture) => {
    const more = amount(picture);
    return more > 0 ? `${more} ${more === 1 ? "entry" : "entries"}` : kind === "signs" ? pictureNames[picture] : undefined;
  };

  function key(e: KeyboardEvent) {
    const by = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
    if (!by) return;
    e.preventDefault();
    const next = (openPictures.indexOf(session.picture) + by + openPictures.length) % openPictures.length;
    session.goTo(openPictures[next]);
    (group.children[next] as HTMLElement).focus();
  }
</script>

<div class={["places", kind, { many: openPictures.length > 2 }]} role="radiogroup" aria-label="Picture" tabindex="-1" bind:this={group} onkeydown={key}>
  {#each openPictures as picture (picture)}
    <button
      type="button"
      role="radio"
      aria-checked={picture === session.picture}
      title={note(picture)}
      tabindex={picture === session.picture ? 0 : -1}
      onclick={() => session.goTo(picture)}
    >
      <span class="sign"><Icon name={pictureIcons[picture]} size={kind === "tabs" ? 22 : 20} />{#if amount(picture) > 0}<i></i>{/if}</span>
      <span class="word">{pictureNames[picture]}</span>
    </button>
  {/each}
</div>

<style>
  .places {
    display: flex;
  }
  button {
    position: relative;
    display: flex;
    align-items: center;
    justify-content: center;
    gap: 8px;
    padding: 0 14px;
    border: 0;
    background: none;
    color: var(--ink2);
    white-space: nowrap;
    cursor: pointer;
  }
  button[aria-checked="true"] {
    color: var(--ink);
    font-weight: 600;
  }
  @media (hover: hover) {
    button:hover {
      color: var(--ink);
    }
  }
  button:focus-visible {
    outline-offset: -3px;
  }
  /* The bar of whatever is chosen, over the border of the bar. */
  button[aria-checked="true"]::after {
    content: "";
    position: absolute;
    left: 8px;
    right: 8px;
    bottom: -1px;
    height: 3px;
    background: var(--ink);
  }
  .sign {
    position: relative;
  }
  .sign i {
    position: absolute;
    right: -3px;
    top: -2px;
    width: 6px;
    height: 6px;
    border-radius: 50%;
    background: var(--ink2);
    box-shadow: 0 0 0 1.5px var(--panel);
  }
  .bar,
  .signs {
    align-self: stretch;
  }
  .signs button {
    min-width: 44px;
    padding: 0 12px;
  }
  .signs .word {
    position: absolute;
    width: 1px;
    height: 1px;
    overflow: hidden;
    clip-path: inset(50%);
  }
  .tabs {
    container-type: inline-size;
    border-top: 1px solid var(--line);
    background: var(--panel);
    padding-bottom: env(safe-area-inset-bottom);
  }
  .tabs button {
    flex: 1 1 0;
    min-width: 0;
    min-height: var(--nav);
    flex-direction: column;
    gap: 2px;
    padding: 0;
    font-size: 0.8125rem;
  }
  .tabs button[aria-checked="true"]::after {
    left: max(8px, 50% - 1.7rem);
    right: max(8px, 50% - 1.7rem);
    top: -1px;
    bottom: auto;
  }
  /* Four words do not fit beside each other in large text; the signs have their names. */
  @container (max-width: 17rem) {
    .many .word {
      position: absolute;
      width: 1px;
      height: 1px;
      overflow: hidden;
      clip-path: inset(50%);
    }
  }
</style>
