<script lang="ts">
  import type { Triple } from "../engine/types.ts";
  import { decimalsOf, onStep, stepOf } from "../project/project.ts";
  import type { Session } from "../session.svelte.ts";
  import { sectionColour } from "../space/scene.ts";
  import { alongAxis, axisOf, offsets } from "../space/section.ts";
  import { spoken } from "../claims.ts";
  import { claimOfSection } from "../line.ts";
  import Icon from "./Icon.svelte";
  import IconButton from "./IconButton.svelte";
  import NumberField from "./NumberField.svelte";
  import Segments from "./Segments.svelte";
  import Sign from "./Sign.svelte";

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
  const open = "Only a closed surface has an inside that can be hatched.";
  const number = $derived(session.entries.length + 1);
  const claim = $derived(claimOfSection(session));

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
<li class={["cut on-raised", { sel: session.atSection }]} aria-current={session.atSection} aria-label="Section" onpointerdown={choose} oninput={choose} onkeydown={(e) => e.key !== "Tab" && choose()}>
  <div class="top">
    <i class="nb" data-curve={sectionColour(session.project)}>{number}</i>
    <h3 class="grow">Section</h3>
    <span class="evidence" data-test="section-evidence">
      {#if claim?.sign}<Sign kind={claim.sign} name={spoken("", claim)} title={claim.sentences[0]} />{/if}
    </span>
    <IconButton icon="close" label="Remove the section" onclick={() => session.toggleSection()} />
  </div>
  <div class="ln">
    <span></span>
    <Segments label="Direction of the plane" options={[["x", "x"], ["y", "y"], ["z", "z"], ["free", "Free"]]} value={axis === null ? "free" : names[axis]} onchange={along} />
  </div>
  {#if axis === null}
    <div class="ln normal">
      {#each names as name, d (name)}
        <NumberField label="Factor of {name}" value={section.normal[d]} step={0.1} letter={name} onchange={(v) => tilt(d, v)} />
      {/each}
    </div>
  {/if}
  <div class="ln valued">
    <span class="letter"><math><mi>{letter}</mi></math></span>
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
  <div class="ln sided">
    <span class="sign" title="Side of the surfaces that is hidden"><Icon name="hide" /></span>
    <div class="flow">
      <Segments label="Side of the surfaces that is hidden" options={[["above", "Above"], ["below", "Below"], ["nothing", "Nothing"]]} value={section.hide} onchange={(hide) => session.cutAt({ hide })} />
      <label class="check">
        <input type="checkbox" aria-label="Hatch the cut face" title={closed ? undefined : open} checked={section.hatch && closed} disabled={!closed} onchange={(e) => session.cutAt({ hatch: e.currentTarget.checked })} /><span aria-hidden="true">Hatch</span>
      </label>
    </div>
  </div>
</li>

<style>
  /* A block of controls that belongs to one entry. The columns are those of the rows above. */
  .cut {
    container-type: inline-size;
    display: grid;
    gap: calc(6px * var(--gap));
    padding: calc(4px * var(--gap)) 16px calc(10px * var(--gap));
    background: var(--raised);
  }
  .sel {
    box-shadow: inset 3px 0 var(--ink);
  }
  .top {
    display: flex;
    align-items: center;
    gap: 12px;
    min-height: max(44px, var(--ctl));
    margin-right: -8px;
    color: var(--ink);
  }
  .top > :global(.btn) {
    margin-left: -12px;
  }
  h3 {
    font-size: 1.0625rem;
    font-weight: 400;
  }
  .evidence {
    display: inline-flex;
    justify-content: center;
    flex: none;
    width: 1.75rem;
  }
  .ln {
    display: grid;
    grid-template-columns: 1.375rem minmax(0, 1fr);
    gap: 0 12px;
    align-items: center;
  }
  .valued {
    grid-template-columns: 1.375rem minmax(0, 1fr) 4.5rem;
  }
  .letter,
  .sign {
    justify-self: center;
  }
  /* The sign stands beside the choice, also where the box needs a line of its own. */
  .sided {
    align-items: start;
  }
  .sign {
    display: grid;
    align-items: center;
    height: calc(var(--ctl) + 2px);
    color: var(--ink2);
  }
  /* Three fields from where the other controls begin. In a narrow sheet they take the whole row, and with large text a row each. */
  .normal {
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 6px;
    margin-left: calc(1.375rem + 12px);
  }
  @container (max-width: 17.5rem) {
    .normal {
      margin-left: 0;
    }
  }
  @container (max-width: 15rem) {
    .normal {
      grid-template-columns: minmax(0, 1fr);
      margin-left: calc(1.375rem + 12px);
    }
  }
  /* The box stands beside the choice where there is room. */
  .flow {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 2px 14px;
  }
  .flow > :global(.seg) {
    flex: 1 1 12rem;
  }
  :global([data-layout="upright"]) .ln {
    max-width: 32rem;
  }
  :global([data-layout="phone"]) .cut {
    gap: 4px;
    padding: 2px 16px 8px;
  }
</style>
