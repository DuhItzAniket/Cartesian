<script lang="ts">
  import Cards from "../parts/Cards.svelte";
  import ExampleCard from "../parts/ExampleCard.svelte";
  import type { Session } from "../session.svelte.ts";
  import { projectOfSystem, systemExamples, type SystemExample } from "./examples.ts";
  import SystemPicture from "./SystemPicture.svelte";

  interface Props {
    session: Session;
    /** By title; all of them if there are none. */
    titles?: readonly string[];
    /** `id` of the heading, if there is one. */
    heading?: string;
    onopen?: () => void;
  }
  let { session, titles, heading, onopen = () => {} }: Props = $props();
  const shown = $derived(titles ? titles.map((t) => systemExamples.find((e) => e.title === t)!) : systemExamples);

  function open(example: SystemExample): void {
    onopen();
    session.begin(projectOfSystem(example));
  }
</script>

<Cards {heading}>
  {#each shown as example (example.title)}
    <li>
      <ExampleCard caption={example.title} name="{example.title}. {example.note}" onclick={() => open(example)}>
        {#snippet picture(side)}<SystemPicture {session} {example} {side} />{/snippet}
      </ExampleCard>
    </li>
  {/each}
</Cards>
