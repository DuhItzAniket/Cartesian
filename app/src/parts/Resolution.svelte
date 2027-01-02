<script lang="ts">
  let { value = $bindable() }: { value: number } = $props();
</script>

<label class="name" for="resolution">Resolution</label>
<select id="resolution" class="field" title="Pixels per inch" bind:value>
  {#each [150, 300, 600] as r (r)}<option value={r}>{r} ppi</option>{/each}
</select>
