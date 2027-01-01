<script lang="ts">
  import { projectOf, type Example } from "../examples.ts";
  import type { Session } from "../session.svelte.ts";
  import ExampleCard from "./ExampleCard.svelte";
  import PlanePicture from "./PlanePicture.svelte";
  import SpacePicture from "./SpacePicture.svelte";

  interface Props {
    session: Session;
    examples: readonly Example[];
    /** `id` of the heading, if there is one. */
    heading?: string;
    onopen?: () => void;
  }
  let { session, examples, heading, onopen = () => {} }: Props = $props();

  /** The word below the picture is a part of the name, also where it is a short form of the title. */
  const nameOf = ({ title, caption, note }: Example) => `${title}${title.toLowerCase().includes(caption.toLowerCase()) ? "" : `, ${caption}`}. ${note}`;

  function open(example: Example) {
    onopen();
    session.begin(projectOf(example));
  }
</script>

<ul aria-label={heading ? undefined : "Examples"} aria-labelledby={heading}>
  {#each examples as example (example.title)}
    <li>
      <ExampleCard caption={example.caption} name={nameOf(example)} onclick={() => open(example)}>
        {#snippet picture(side)}
          {#if example.space}<SpacePicture {session} {example} {side} />{:else}<PlanePicture {session} {example} {side} />{/if}
        {/snippet}
      </ExampleCard>
    </li>
  {/each}
</ul>

<style>
  /* The place decides how many stand side by side at most; with large text there are fewer. */
  ul {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(max(3.75rem, (100% - (var(--across) - 1) * 12px) / var(--across) - 0.1px), 1fr));
    gap: 10px 12px;
  }
  li {
    display: grid;
  }
</style>
