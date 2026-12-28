<script lang="ts">
  /** With `space`, the table begins with equations of surfaces. */
  let { space = false }: { space?: boolean } = $props();
</script>

<section class="sec">
  <h2>What can be typed</h2>
  <table class="s">
    <tbody>
      {#if space}
        <tr><td>z = x*y</td><td>height over every point</td></tr>
        <tr><td>x^2 + y^2 + z^2 = 9</td><td>closed surface</td></tr>
        <tr><td>max(|x|, |y|, |z|, |w|) = 1</td><td>cube in four dimensions</td></tr>
      {/if}
      <tr><td>x^2 or x²</td><td>power</td></tr>
      <tr><td>2x, xy or 2*x</td><td>product</td></tr>
      <tr><td>sin x, cos x, e^x, ln x</td><td>functions</td></tr>
      <tr><td>tan, sinh, log_2(x)</td><td>rewritten</td></tr>
      <tr><td>sqrt(x), cbrt(x), |x|</td><td>roots, absolute value</td></tr>
      <tr><td>pi, e, alpha, x_1</td><td>constants and names</td></tr>
      <tr><td>a, b, c</td><td>become sliders</td></tr>
      <tr><td>\frac{"{x}{2}"}</td><td>LaTeX</td></tr>
    </tbody>
  </table>
</section>

<style>
  table {
    width: 100%;
    border-collapse: collapse;
  }
  td {
    padding: 4px 0;
    border-bottom: 1px solid var(--line);
  }
  td:last-child {
    text-align: right;
    color: var(--ink2);
  }
</style>
