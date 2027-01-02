<script lang="ts">
  import { projectOf, type Example } from "../examples.ts";
  import type { Session } from "../session.svelte.ts";
  import Cards from "./Cards.svelte";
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

<Cards {heading}>
  {#each examples as example (example.title)}
    <li>
      <ExampleCard caption={example.caption} name={nameOf(example)} onclick={() => open(example)}>
        {#snippet picture(side)}
          {#if example.space}<SpacePicture {session} {example} {side} />{:else}<PlanePicture {session} {example} {side} />{/if}
        {/snippet}
      </ExampleCard>
    </li>
  {/each}
</Cards>
