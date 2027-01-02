<script lang="ts">
  import { icons, type IconName } from "./icons.ts";
  let { name, size = 20 }: { name: IconName; size?: number } = $props();
</script>

<svg
  style:width="{size / 16}rem"
  style:height="{size / 16}rem"
  viewBox="0 0 24 24"
  fill="none"
  stroke="currentColor"
  stroke-width="1.5"
  stroke-linejoin="round"
  stroke-linecap="round"
  aria-hidden="true"
>
  {@html icons[name]}
</svg>

<style>
  svg {
    flex: none;
  }
</style>
