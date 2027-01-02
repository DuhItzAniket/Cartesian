<script lang="ts">
  import { newProject } from "../project/project.ts";
  import Cards from "../parts/Cards.svelte";
  import ExampleCard from "../parts/ExampleCard.svelte";
  import type { Session } from "../session.svelte.ts";
  import BoylePicture from "./BoylePicture.svelte";
  import { boyle } from "./examples.ts";

  interface Props {
    session: Session;
    /** `id` of the heading, if there is one. */
    heading?: string;
    onopen?: () => void;
  }
  /** Only measured data, so there is one. */
  let { session, heading, onopen = () => {} }: Props = $props();

  function open(): void {
    onopen();
    session.begin({ ...newProject([], boyle.name), data: boyle, picture: "data" });
  }
</script>

<Cards {heading}>
  <li>
    <ExampleCard caption="Boyle 1662" name="Boyle 1662. Volume and pressure of enclosed air, 25 pairs" onclick={open}>
      {#snippet picture(side)}<BoylePicture {side} />{/snippet}
    </ExampleCard>
  </li>
</Cards>
