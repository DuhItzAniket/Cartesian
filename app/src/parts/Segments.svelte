<script lang="ts" generics="T extends string">
  interface Props {
    label: string;
    /** Value, text, and a longer name where the text is a short form. */
    options: readonly (readonly [T, string, string?])[];
    value: T;
    onchange: (value: T) => void;
  }
  let { label, options, value, onchange }: Props = $props();
  let group: HTMLDivElement;

  function key(e: KeyboardEvent) {
    const by = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[e.key];
    if (!by) return;
    e.preventDefault();
    const at = options.findIndex(([v]) => v === value);
    const next = (at + by + options.length) % options.length;
    onchange(options[next][0]);
    (group.children[next] as HTMLElement).focus();
  }
</script>

<div class="seg" role="radiogroup" aria-label={label} tabindex="-1" bind:this={group} onkeydown={key}>
  {#each options as [v, text, name] (v)}
    <button type="button" role="radio" aria-label={name} title={name} aria-checked={v === value} tabindex={v === value ? 0 : -1} onclick={() => onchange(v)}>
      {#if /^[xyzw]$/.test(text)}<i class="axis">{text}</i>{:else}{text}{/if}
    </button>
  {/each}
</div>

<style>
  .axis {
    font: italic 400 1.15em/1 var(--math);
  }
</style>
