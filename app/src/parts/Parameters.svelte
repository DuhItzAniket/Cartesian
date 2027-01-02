<script lang="ts">
  import type { FormulaNode } from "../engine/types.ts";
  import type { Parameter } from "../project/project.ts";
  import type { Session } from "../session.svelte.ts";
  import Slider from "./Slider.svelte";

  /** The values of the letters, at the end of a sheet. */
  let { session, letters }: { session: Session; letters: readonly { readonly parameter: Parameter; readonly letter: FormulaNode }[] } = $props();
</script>

{#if letters.length > 0}
  <section class="params" aria-labelledby="parameters">
    <h2 id="parameters" class="hidden-text">Parameters</h2>
    <ul>
      {#each letters as { parameter, letter } (parameter.name)}<Slider {session} {parameter} tree={letter} />{/each}
    </ul>
  </section>
{/if}

<style>
  .params {
    padding: 8px 0;
  }
  .params::before {
    content: "";
    display: block;
    height: 1px;
    margin: 0 16px 8px;
    background: var(--line);
  }
  :global([data-layout="phone"]) .params {
    padding: 0 0 4px;
  }
  :global(:is([data-layout="phone"], [data-layout="upright"])) .params::before {
    display: none;
  }
  /* Beside the formulas there, across the whole width of the window. */
  :global([data-layout="upright"]) .params {
    border-left: 1px solid var(--line);
  }
</style>
