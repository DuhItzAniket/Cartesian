<script lang="ts">
  import type { Equation } from "../project/project.ts";
  import type { Session } from "../session.svelte.ts";
  import Icon from "./Icon.svelte";

  let { session, equation }: { session: Session; equation: Equation } = $props();
  const state = $derived(session.told.get(equation.id));
  const word = $derived(state?.kind === "surface" && !state.moved ? state.result.evidence : "Preview");
  const late = $derived(session.isLate(equation.id));
</script>

<!-- The word belongs to the curve or the surface on the screen. While a value changes, that is a former one. -->
{#if session.changing === "value" && (state?.kind === "enclosed" || state?.kind === "plotting") && !session.inSpace}
  <p class="s m" data-test="evidence">Changing</p>
{:else if state?.kind === "surface"}
  <p class="s sign" data-test="evidence"><Icon name={word === "Measured" ? "measured" : "preview"} size={18} /><b>{word}</b></p>
{:else if state?.kind === "shape"}
  <p class="s sign" data-test="evidence"><Icon name="measured" size={18} /><b>Measured</b></p>
{:else if state?.kind === "enclosed" && session.isSeen(equation.id)}
  <p class="s enclosed" data-test="evidence"><Icon name="enclosed" size={18} /><b>Enclosed</b></p>
{:else if state?.kind === "hidden"}
  <p class="s m" data-test="evidence">Hidden, not computed</p>
{:else if state?.kind === "refused"}
  <p class="s wrong" data-test="evidence"><Icon name="warning" size={18} /><b>{state.message}</b></p>
{:else if state?.kind === "stopped"}
  <p class="s m" data-test="evidence">
    Stopped <button type="button" class="link" onclick={() => session.resume(equation.id)}>{session.inSpace ? "Compute again" : "Plot again"}</button>
  </p>
{:else if late}
  <p class="s m" data-test="evidence">{session.inSpace ? "Computing" : "Plotting"}</p>
{/if}

<style>
  p {
    display: flex;
    align-items: center;
    gap: 6px;
  }
  /* The sign stays, and the word for screen readers. */
  @media (max-width: 374px) {
    .enclosed b {
      position: absolute;
      width: 1px;
      height: 1px;
      overflow: hidden;
      clip-path: inset(50%);
    }
  }
  /* On phones the sign says it, as in the line below the picture, and the formula needs the room. */
  :global([data-layout="phone"]) .sign b {
    position: absolute;
    width: 1px;
    height: 1px;
    overflow: hidden;
    clip-path: inset(50%);
  }
  .link {
    border: 0;
    background: none;
    padding: 0 4px;
    text-decoration: underline;
    text-underline-offset: 3px;
    cursor: pointer;
  }
</style>
