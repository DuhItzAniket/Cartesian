<script lang="ts">
  import { files } from "#files";
  import { isHex } from "../appearance/colour.ts";
  import { readPalette, writePalette } from "../appearance/palette-file.ts";
  import { colourLabels, curveNames, paletteKeys, palettes, weaknesses, type ColourName, type Mode } from "../appearance/palettes.ts";
  import { curveWidths, densities, modes, settings, textSizes, type PaletteChoice } from "../appearance/settings.svelte.ts";
  import { messageOf } from "../session.svelte.ts";
  import Icon from "./Icon.svelte";
  import IconButton from "./IconButton.svelte";
  import Segments from "./Segments.svelte";

  const choices = $derived(settings.choices);
  const colours = $derived(settings.colours);
  const own = $derived(choices.palette === "own");
  const weak = $derived(own ? weaknesses(settings.colours) : []);
  let said = $state<{ text: string; lines: string[]; wrong: boolean } | null>(null);
  const editable: readonly ColourName[] = [...curveNames, "paper", "panel", "raised", "ink", "ink2", "enclosed", "pos", "neg", "bad"];

  const names: Record<PaletteChoice, string> = { ...(Object.fromEntries(paletteKeys.map((k) => [k, palettes[k].name])) as Record<PaletteChoice, string>), own: "Own colours" };
  const notes: Record<PaletteChoice, string> = {
    standard: "Curves stay apart in red-green blindness.",
    contrast: "Text and borders in black and white.",
    colourblind: "Curves stay apart in all three kinds of colour blindness.",
    grey: "For print and monochrome screens. Curves are told apart by their numbers.",
    own: "Your changes to a ready palette.",
  };

  function choose(key: PaletteChoice) {
    const { palette, own } = settings.choices;
    // Own colours start from the palette that was in use.
    const untouched = Object.keys(own.light).length + Object.keys(own.dark).length === 0;
    if (key === "own" && palette !== "own" && untouched) settings.change({ palette: key, own: { ...own, base: palette } });
    else settings.change({ palette: key });
  }

  function set(name: ColourName, value: string) {
    if (!isHex(value)) return;
    const { own } = settings.choices;
    const mode: Mode = settings.mode;
    settings.change({ own: { ...own, [mode]: { ...own[mode], [name]: value.toLowerCase() } } });
  }

  function restore() {
    const { own } = settings.choices;
    settings.change({ own: { ...own, [settings.mode]: {} } });
  }

  async function save() {
    try {
      const { own } = settings.choices;
      const saved = await files.save(own.name, [{ ending: "palette", content: writePalette(own) }]);
      if (saved) said = { text: `Saved as ${saved.written[0]}.`, lines: [], wrong: false };
    } catch (error) {
      said = { text: messageOf(error), lines: [], wrong: true };
    }
  }

  async function open() {
    try {
      const file = await files.open("palette");
      if (!file) return;
      const { palette, notes: lines } = readPalette(file.text);
      settings.change({ palette: "own", own: palette });
      said = { text: `The palette "${palette.name}" is in use.`, lines, wrong: lines.length > 0 };
    } catch (error) {
      said = { text: messageOf(error), lines: [], wrong: true };
    }
  }
</script>

<div class="form">
  <span class="name">Mode</span>
  <Segments label="Mode" options={modes.map((m) => [m, { system: "System", light: "Light", dark: "Dark" }[m]] as const)} value={choices.mode} onchange={(mode) => settings.change({ mode })} />

  <span class="name first" id="palette">Palette</span>
  <div class="palettes" role="radiogroup" aria-labelledby="palette">
    {#each [...paletteKeys, "own"] as const as k (k)}
      <div class="palette">
        <label title={notes[k]}>
          <input type="radio" name="palette" value={k} checked={choices.palette === k} aria-describedby="note-{k}" onchange={() => choose(k)} />
          <span class="grow">{names[k]}{#if k === "standard" && choices.palette === k && settings.systemContrast}<span class="m s state">High contrast by the system</span>{/if}</span>
          {#if k !== "own"}
            <span class="sample" style:background={palettes[k][settings.mode].paper} style:border-color={palettes[k][settings.mode].edge}>
              {#each curveNames as c (c)}<i style:background={palettes[k][settings.mode][c]}></i>{/each}
            </span>
          {/if}
        </label>
        <span class="hidden-text" id="note-{k}">{notes[k]}</span>
        {#if k === "own" && !own}<IconButton icon="folder" label="Open palette" onclick={open} />{/if}
      </div>
    {/each}
  </div>

  {#if own}
    <div class="whole" role="group" aria-label="Own colours, {settings.mode} mode">
      <div class="own">
        {#each editable as name (name)}
          <label>
            <input type="color" value={colours[name]} oninput={(e) => set(name, e.currentTarget.value)} />
            <span class="grow">{colourLabels[name]}</span>
            <input class="field code" type="text" aria-label="{colourLabels[name]}, value" value={colours[name]} maxlength="7" spellcheck="false" onchange={(e) => { set(name, e.currentTarget.value.trim()); e.currentTarget.value = settings.colours[name]; }} />
          </label>
        {/each}
      </div>
      <div data-test="contrast" aria-live="polite">
        {#if weak.length === 0}
          <p class="good"><Icon name="check" size={18} />Text &ge; 4.5, curves and borders &ge; 3</p>
        {:else}
          {#each weak as w (w.name)}
            <div class="weak">
              <Icon name="warning" />
              <p class="grow"><b>{colourLabels[w.name]}</b> has a contrast of {(Math.floor(w.contrast * 10) / 10).toFixed(1)} on "{colourLabels[w.ground]}". It needs {w.needed}.</p>
              {#if w.proposal}
                <button type="button" class="btn" onclick={() => set(w.name, w.proposal!)}><i class="swatch" style:background={w.proposal}></i>Use {w.proposal}</button>
              {:else}<span class="s m">No colour of this hue is readable on all its grounds.</span>{/if}
            </div>
          {/each}
        {/if}
      </div>
      <div class="buttons">
        <button type="button" class="btn" onclick={save} aria-label="Save palette">Save</button>
        <button type="button" class="btn" onclick={open} aria-label="Open palette">Open</button>
        <button type="button" class="btn" onclick={restore} aria-label="Restore {settings.mode} colours">Restore</button>
      </div>
    </div>
  {/if}
  {#if said}
    <div class={["whole s", { wrong: said.wrong }]} role="status"><p>{said.text}</p>{#each said.lines as line, i (i)}<p class="m">{line}</p>{/each}</div>
  {/if}

  <span class="name">Text size</span>
  <Segments label="Text size" options={textSizes.map((s) => [String(s), `${Math.round(100 * s)} %`] as const)} value={String(choices.textSize)} onchange={(v) => settings.change({ textSize: Number(v) as (typeof textSizes)[number] })} />
  <span class="name">Density</span>
  <Segments label="Density" options={densities.map((d) => [d, { compact: "Compact", normal: "Normal", roomy: "Roomy" }[d]] as const)} value={choices.density} onchange={(density) => settings.change({ density })} />
  <span class="name">Curve width</span>
  <Segments label="Curve width" options={curveWidths.map((w) => [String(w), `${w} px`] as const)} value={String(choices.curveWidth)} onchange={(v) => settings.change({ curveWidth: Number(v) as (typeof curveWidths)[number] })} />
</div>

<style>
  .form {
    display: grid;
    grid-template-columns: 6.5rem minmax(0, 1fr);
    align-items: center;
    justify-items: start;
    gap: 20px 16px;
  }
  .form :global(.seg > button) {
    padding: 0 0.875rem;
  }
  .name {
    color: var(--ink2);
  }
  /* On the line of the first palette. */
  .first {
    align-self: start;
    margin-top: -4px;
    line-height: max(2.5rem, var(--ctl));
  }
  .palettes {
    justify-self: stretch;
    margin: -4px 0;
  }
  .palette {
    display: flex;
    align-items: center;
    border-bottom: 1px solid var(--line);
  }
  .palette:last-child {
    border: 0;
  }
  .palette label {
    flex: 1;
    display: flex;
    align-items: center;
    gap: 12px;
    min-width: 0;
    min-height: max(2.5rem, var(--ctl));
    cursor: pointer;
  }
  /* The picture of the folder ends where the samples end. */
  .palette > :global(.btn) {
    margin-right: calc((1.25rem - var(--ctl)) / 2 - 3px);
    color: var(--ink2);
  }
  .state {
    margin-left: 10px;
  }
  input[type="radio"] {
    appearance: none;
    flex: none;
    width: 1.125rem;
    height: 1.125rem;
    border: 1.5px solid var(--edge);
    border-radius: 50%;
    background: var(--raised);
    cursor: pointer;
  }
  input[type="radio"]:checked {
    border: 0.35rem solid var(--ink);
  }
  .sample {
    display: flex;
    gap: 4px;
    padding: 5px 7px;
    border: 1px solid;
    border-radius: var(--r);
  }
  .sample i {
    width: 10px;
    height: 14px;
  }
  .whole {
    grid-column: 1 / -1;
    justify-self: stretch;
  }
  .own {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(15rem, 1fr));
    gap: 4px 24px;
  }
  .own label {
    display: flex;
    align-items: center;
    gap: 10px;
    min-height: var(--ctl);
  }
  .own .grow {
    text-wrap: balance;
    line-height: 1.3;
  }
  input[type="color"] {
    flex: none;
    width: var(--ctl);
    height: var(--ctl);
    padding: 2px;
    border: 1px solid var(--edge);
    border-radius: var(--r);
    background: var(--raised);
    cursor: pointer;
  }
  .code {
    width: 5.75rem;
  }
  .good {
    display: flex;
    gap: 6px;
    margin: 12px 0;
    color: var(--ink2);
  }
  .weak {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px 10px;
    padding: 8px 0;
    border-bottom: 1px solid var(--line);
  }
  .weak p {
    min-width: 12rem;
    line-height: 1.35;
  }
  .weak :global(svg) {
    color: var(--bad);
  }
  .swatch {
    width: 1.125rem;
    height: 1.125rem;
    border-radius: 2px;
  }
  .buttons {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
    margin-top: 12px;
  }
  .wrong > p:first-child {
    color: var(--bad);
  }
  /* Every label above its control, and the controls over the whole width. */
  :global([data-layout="phone"]) .form {
    grid-template-columns: minmax(0, 1fr);
    justify-items: stretch;
    gap: 6px;
  }
  :global([data-layout="phone"]) .name:not(:first-child),
  :global([data-layout="phone"]) .whole {
    margin-top: 10px;
  }
  :global([data-layout="phone"]) .first {
    line-height: 1.4;
  }
  :global([data-layout="phone"]) .palettes {
    margin: 0;
  }
  :global([data-layout="phone"]) .form :global(.seg > button) {
    padding: 0 0.25rem;
  }
</style>
