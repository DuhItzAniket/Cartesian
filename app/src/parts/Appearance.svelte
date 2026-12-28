<script lang="ts">
  import { files } from "#files";
  import { isHex } from "../appearance/colour.ts";
  import { readPalette, writePalette } from "../appearance/palette-file.ts";
  import { colourLabels, curveNames, paletteKeys, palettes, weaknesses, type ColourName, type Mode } from "../appearance/palettes.ts";
  import { curveWidths, densities, logos, modes, settings, textSizes, type PaletteChoice } from "../appearance/settings.svelte.ts";
  import { messageOf } from "../session.svelte.ts";
  import Icon from "./Icon.svelte";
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

<div class="page">
  <div class="block">
    <span class="name">Light and dark</span>
    <Segments label="Light and dark" options={modes.map((m) => [m, { system: "As the system", light: "Light", dark: "Dark" }[m]] as const)} value={choices.mode} onchange={(mode) => settings.change({ mode })} />
  </div>

  <fieldset>
    <legend>Palette</legend>
    {#each [...paletteKeys, "own"] as const as k (k)}
      <label class="palette">
        <input type="radio" name="palette" value={k} checked={choices.palette === k} onchange={() => choose(k)} />
        <span class="grow"><span>{names[k]}</span><span class="s m">{notes[k]}</span></span>
        {#if k !== "own"}
          <span class="sample" style:background={palettes[k][settings.mode].paper} style:border-color={palettes[k][settings.mode].edge}>
            {#each curveNames as c (c)}<i style:background={palettes[k][settings.mode][c]}></i>{/each}
          </span>
        {/if}
      </label>
    {/each}
    {#if settings.systemContrast && choices.palette === "standard"}
      <p class="s m">The system asks for high contrast. The palette High contrast is used in place of Standard.</p>
    {/if}
  </fieldset>

  {#if own}
    <fieldset>
      <legend>Own colours, {settings.mode} mode</legend>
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
          <p class="s good"><Icon name="check" size={18} />All colours are readable: text has a contrast of at least 4.5, curves and borders of at least 3.</p>
        {:else}
          {#each weak as w (w.name)}
            <div class="weak">
              <Icon name="warning" />
              <p class="s grow"><b>{colourLabels[w.name]}</b> has a contrast of {(Math.floor(w.contrast * 10) / 10).toFixed(1)} on "{colourLabels[w.ground]}". It needs {w.needed}.</p>
              {#if w.proposal}
                <button type="button" class="btn" onclick={() => set(w.name, w.proposal!)}><i class="swatch" style:background={w.proposal}></i>Use {w.proposal}</button>
              {:else}<span class="s m">No colour of this hue is readable on all its grounds.</span>{/if}
            </div>
          {/each}
        {/if}
      </div>
      <div class="row buttons">
        <button type="button" class="btn" onclick={save}><Icon name="export" />Save palette</button>
        <button type="button" class="btn" onclick={open}><Icon name="folder" />Open palette</button>
        <button type="button" class="btn" onclick={restore}>Restore {settings.mode} colours</button>
      </div>
    </fieldset>
  {:else}
    <div class="row buttons"><button type="button" class="btn" onclick={open}><Icon name="folder" />Open palette</button></div>
  {/if}
  {#if said}
    <div class={["s", { wrong: said.wrong }]} role="status"><p>{said.text}</p>{#each said.lines as line (line)}<p class="m">{line}</p>{/each}</div>
  {/if}

  <div class="block">
    <span class="name">Size of the text</span>
    <Segments label="Size of the text" options={textSizes.map((s) => [String(s), `${Math.round(100 * s)} %`] as const)} value={String(choices.textSize)} onchange={(v) => settings.change({ textSize: Number(v) as (typeof textSizes)[number] })} />
    <p class="s m">On top of the size that the system or the browser sets.</p>
  </div>
  <div class="block">
    <span class="name">Density</span>
    <Segments label="Density" options={densities.map((d) => [d, { compact: "Compact", normal: "Normal", roomy: "Roomy" }[d]] as const)} value={choices.density} onchange={(density) => settings.change({ density })} />
    <p class="s m">Controls for fingers keep their size on touch screens and narrow windows.</p>
  </div>
  <div class="block">
    <span class="name">Width of curves</span>
    <Segments label="Width of curves" options={curveWidths.map((w) => [String(w), `${w} px`] as const)} value={String(choices.curveWidth)} onchange={(v) => settings.change({ curveWidth: Number(v) as (typeof curveWidths)[number] })} />
    <p class="s m">For equations without a width of their own.</p>
  </div>
  <div class="block">
    <span class="name">Logo</span>
    <Segments label="Logo" options={logos.map((l) => [l, { ink: "Ink black", light: "Light" }[l]] as const)} value={choices.logo} onchange={(logo) => settings.change({ logo })} />
    <p class="s m">
      Changes the logo in the application{#if files.keepsFile}{" "}and, on computers, the picture of the window while it runs. The icon in the menus of the system stays ink black{/if}.
    </p>
  </div>
</div>

<style>
  .page {
    display: grid;
    gap: 20px;
    width: 100%;
    max-width: 44rem;
  }
  .block {
    display: grid;
    gap: 6px;
    justify-items: start;
  }
  .name,
  legend {
    font-weight: 600;
    padding: 0;
  }
  fieldset {
    border: 0;
    padding: 0;
    min-width: 0;
    display: grid;
    gap: 2px;
  }
  legend {
    margin-bottom: 6px;
  }
  .palette {
    display: flex;
    align-items: center;
    gap: 12px;
    min-height: 3rem;
    padding: 4px 0;
    border-bottom: 1px solid var(--line);
    cursor: pointer;
  }
  .palette .grow {
    display: grid;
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
    padding: 6px 8px;
    border: 1px solid;
    border-radius: var(--r);
  }
  .sample i {
    width: 10px;
    height: 16px;
  }
  .own {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(17rem, 1fr));
    gap: 4px 24px;
  }
  .own label {
    display: flex;
    align-items: center;
    gap: 10px;
    min-height: var(--ctl);
  }
  input[type="color"] {
    flex: none;
    width: 2.25rem;
    height: max(1.75rem, calc(var(--ctl) - 0.5rem));
    padding: 2px;
    border: 1px solid var(--edge);
    border-radius: var(--r);
    background: var(--raised);
    cursor: pointer;
  }
  .code {
    width: 6rem;
  }
  .good {
    display: flex;
    gap: 6px;
    margin: 10px 0;
    color: var(--ink2);
  }
  .weak {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px 10px;
    padding: 6px 0;
    border-bottom: 1px solid var(--line);
  }
  .weak p {
    min-width: 12rem;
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
    flex-wrap: wrap;
  }
  fieldset .buttons {
    margin-top: 10px;
  }
  .wrong > p:first-child {
    color: var(--bad);
  }
  :global([data-layout="phone"]) .block > :global(.seg) {
    width: 100%;
  }
  :global([data-layout="phone"]) .palette .sample i {
    width: 6px;
  }
</style>
