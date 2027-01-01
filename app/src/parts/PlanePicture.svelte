<script module lang="ts">
  import type { PlotResult } from "../engine/types.ts";
  /** The results of the examples, which stay the same as long as the page is there. */
  const known = new Map<string, readonly PlotResult[]>();
</script>

<script lang="ts">
  // A small picture of an example in the plane: the curves and nothing that explains them.
  import { onMount } from "svelte";
  import type { Example } from "../examples.ts";
  import { messageOf, type Session } from "../session.svelte.ts";
  import Picture from "./Picture.svelte";

  let { session, example, side }: { session: Session; example: Example; side: number } = $props();
  const reach = $derived(example.cardReach ?? example.reach);
  let results = $state.raw<readonly PlotResult[]>([]);

  async function compute(): Promise<readonly PlotResult[]> {
    const { equations, parameters = {} } = example;
    const view = { xMin: -reach, xMax: reach, yMin: -reach, yMax: reach };
    return Promise.all(
      equations.map(async (equation) => {
        await session.read(equation);
        const reading = session.reading(equation);
        const values = Object.fromEntries(Object.entries(parameters).filter(([name]) => reading?.ok && reading.parameters.includes(name)));
        return session.engine.plot({ equation, parameters: values, view, depth: 10 });
      }),
    );
  }
  // Once, and not again with every formula that is read. Without a result the square stays empty, and the line says why.
  onMount(async () => {
    try {
      const all = known.get(example.title) ?? (await compute());
      known.set(example.title, all);
      session.engineVersion = all[0].engineVersion;
      results = all;
    } catch (error) {
      session.say({ text: messageOf(error), wrong: true });
    }
  });
</script>

{#if results.length > 0}
  <Picture
    label=""
    smooth
    size={{ width: side, height: side }}
    camera={{ x: 0, y: 0, unitsPerPixel: (2 * reach) / side }}
    curves={results.map((result, i) => ({ number: i + 1, colour: i + 1, width: 1.25, result, stale: false }))}
  />
{/if}
