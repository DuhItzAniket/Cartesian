<script lang="ts">
  import type { Snippet } from "svelte";

  interface Props {
    /** Whatever the line shows; it is measured again when this changes. */
    of: unknown;
    title?: string;
    children: Snippet;
  }
  /**
   * A formula in a row of the sheet. It may take three lines. Not everything is seen if a part is wider than the line, or if
   * there are more; the letters get a little smaller then, and if that is not enough, the end fades out.
   */
  let { of, title, children }: Props = $props();
  let cut = $state(false);
  const LEAST = 0.8;
  /** The box of a formula ends with the line, whatever is in it, so only the width that could be scrolled says how much is needed. */
  function measured(node: HTMLElement) {
    // Neither another formula nor the font of the formulas needs to change the size of the line.
    void of;
    const look = () => {
      const size = (share: number) => node.style.setProperty("--shrink", share.toFixed(2));
      size(1);
      let share = Math.floor((node.clientWidth / node.scrollWidth) * 50) / 50;
      for (; share < 1 && share >= LEAST; share -= 0.02) {
        size(share);
        if (node.scrollWidth <= node.clientWidth) break;
      }
      if (share < LEAST) size(LEAST);
      cut = node.scrollWidth > node.clientWidth || (node.firstElementChild as HTMLElement).offsetHeight > node.clientHeight;
    };
    const observer = new ResizeObserver(look);
    observer.observe(node);
    if (node.firstElementChild) observer.observe(node.firstElementChild);
    document.fonts.addEventListener("loadingdone", look);
    return () => {
      observer.disconnect();
      document.fonts.removeEventListener("loadingdone", look);
    };
  }
</script>

<!-- A line of its own: some web views centre the content of a button that is too wide for it. -->
<span class={["line", { cut }]} {title} {@attach measured}><span>{@render children()}</span></span>

<style>
  .line {
    display: block;
    width: 100%;
    max-height: calc(5.8em + 6px);
    padding: 3px 0;
    line-height: 1.5;
    text-wrap: balance;
    overflow: hidden;
    overflow-wrap: anywhere;
  }
  /* What goes on in the next line stands a little further to the right. */
  .line > span {
    display: block;
    width: fit-content;
    padding-left: 1em;
    text-indent: -1em;
  }
  .line :global(math) {
    text-indent: 0;
  }
  .line :global(math) {
    font-size: calc(1.22em * var(--shrink, 1));
  }
  .line.cut {
    mask-image: linear-gradient(to left, transparent, currentColor 1.5rem);
  }
</style>
