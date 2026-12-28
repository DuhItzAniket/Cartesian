<script lang="ts">
  import type { Triple } from "../engine/types.ts";
  import { decimalsOf, onStep, stepOf } from "../project/project.ts";
  import type { Session } from "../session.svelte.ts";
  import { sectionColour } from "../space/scene.ts";
  import { alongAxis, axisOf, offsets } from "../space/section.ts";
  import IconButton from "./IconButton.svelte";
  import NumberField from "./NumberField.svelte";
  import Segments from "./Segments.svelte";

  /** The plane that cuts the surfaces, as an entry of the list. */
  let { session }: { session: Session } = $props();
  const section = $derived(session.project.space.section!);
  const box = $derived(session.project.space.box);
  const axis = $derived(axisOf(section));
  const ends = $derived(offsets(section.normal, box));
  const step = $derived(stepOf({ name: "", value: 0, min: ends[0], max: ends[1] }));
  const names = ["x", "y", "z"] as const;
  const letter = $derived(axis === null ? "d" : names[axis]);
  /** The surfaces must be closed, or nothing has an inside. */
  const closed = $derived(session.entries.some((e) => session.space.meshOf(e.id)?.result?.facts.closed));
  const number = $derived(session.entries.length + 1);

  function along(choice: string) {
    if (choice !== "free") {
      const d = names.indexOf(choice as "x") as 0 | 1 | 2;
      const [low, high] = [box[`${names[d]}Min`], box[`${names[d]}Max`]];
      session.cutAt({ normal: alongAxis(d), offset: Number(((low + high) / 2).toPrecision(6)) });
    } else if (axis !== null) {
      // Through the middle of the box, so that something is seen.
      const middle = names.reduce((sum, n) => sum + (box[`${n}Min`] + box[`${n}Max`]) / 2, 0);
      session.cutAt({ normal: [1, 1, 1], offset: Number(middle.toPrecision(6)) });
    }
  }
  function tilt(d: number, value: number) {
    const normal = [...section.normal] as [number, number, number];
    normal[d] = value;
    if (normal.every((n) => n === 0)) return session.say({ text: "One of the three numbers must not be 0.", wrong: true });
    session.cutAt({ normal: normal as Triple }, "normal");
  }
  /** Not by the focus alone, which passes on its way to the picture. */
  const choose = () => (session.atSection = true);
  const place = (value: number) => session.cutAt({ offset: value }, "section");
</script>

<!-- svelte-ignore a11y_no_noninteractive_element_interactions -->
<li class={["cut", { sel: session.atSection }]} aria-current={session.atSection} aria-label="Section" onpointerdown={choose} oninput={choose} onkeydown={(e) => e.key !== "Tab" && choose()}>
  <div class="row top">
    <i class="nb" data-curve={sectionColour(session.project)}>{number}</i>
    <h3 class="grow">Section</h3>
    <IconButton icon="close" label="Remove the section" onclick={() => session.toggleSection()} />
  </div>
  <div class="set">
    <span class="name">Plane</span>
    <Segments label="Direction of the plane" options={[["x", "x"], ["y", "y"], ["z", "z"], ["free", "Free"]]} value={axis === null ? "free" : names[axis]} onchange={along} />
  </div>
  {#if axis === null}
    <div class="normal">
      {#each names as name, d (name)}
        <NumberField label="Factor of {name}" value={section.normal[d]} step={0.1} onchange={(v) => tilt(d, v)} />
        <span class="math">{name}{d < 2 ? " +" : " = d"}</span>
      {/each}
    </div>
  {/if}
  <div class="place">
    <span class="math">{letter}</span>
    <input
      type="range"
      class="slider"
      min={ends[0]}
      max={ends[1]}
      step="any"
      value={section.offset}
      aria-label="Position of the section"
      aria-valuetext="{letter} = {section.offset}"
      oninput={(e) => place(onStep(e.currentTarget.valueAsNumber, step))}
      onchange={() => session.endGroup()}
      onkeydown={(e) => {
        const by = { ArrowRight: 1, ArrowUp: 1, ArrowLeft: -1, ArrowDown: -1, PageUp: 10, PageDown: -10 }[e.key];
        if (!by) return;
        e.preventDefault();
        place(onStep(section.offset + by * step, step));
      }}
    />
    <NumberField label="{letter} of the section" value={section.offset} decimals={decimalsOf(step)} {step} onchange={place} />
  </div>
  <div class="set">
    <span class="name">Hide</span>
    <Segments label="Side of the surfaces that is hidden" options={[["above", "Above"], ["below", "Below"], ["nothing", "Nothing"]]} value={section.hide} onchange={(hide) => session.cutAt({ hide })} />
  </div>
  <label class="check">
    <input type="checkbox" checked={section.hatch && closed} disabled={!closed} onchange={(e) => session.cutAt({ hatch: e.currentTarget.checked })} />Hatch the cut face
  </label>
  {#if !closed}<p class="s m">Only a closed surface has an inside that can be hatched.</p>{/if}
</li>

<style>
  .cut {
    display: grid;
    gap: 8px;
    padding: calc(10px * var(--gap)) 16px calc(12px * var(--gap));
    border-bottom: 1px solid var(--line);
  }
  .sel {
    background: var(--raised);
    box-shadow: inset 3px 0 var(--ink);
  }
  .top {
    gap: 12px;
    margin-right: -8px;
  }
  .set {
    grid-template-columns: 4.5rem minmax(0, 1fr);
  }
  .math {
    font: italic 400 1.15em var(--math);
    white-space: nowrap;
  }
  .place {
    display: grid;
    grid-template-columns: 1.25rem minmax(0, 1fr) 4.75rem;
    gap: 10px;
    align-items: center;
  }
  .normal {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr) auto);
    gap: 6px;
    align-items: center;
  }
  :global([data-layout="tablet"]) .set {
    grid-template-columns: minmax(0, 1fr);
    gap: 4px;
  }
</style>
