/**
 * Some browsers leave a gap behind a root, as wide as a letter, and a sum reads as if something were missing there. How wide
 * it is, is measured once with the font for formulas; the style sheet takes it back.
 */
export async function measureRoot(): Promise<void> {
  await document.fonts.load('100px "STIX Two Math"', "x\u221a");
  const element = (name: string) => document.createElementNS("http://www.w3.org/1998/Math/MathML", name);
  const [math, root, letter] = [element("math"), element("msqrt"), element("mi")];
  letter.textContent = "x";
  Object.assign(math.style, { position: "absolute", visibility: "hidden", fontSize: "100px" });
  root.style.margin = "0";
  root.append(letter);
  math.append(root);
  document.body.append(math);
  const gap = (root.getBoundingClientRect().right - letter.getBoundingClientRect().right) / 100;
  math.remove();
  if (gap > 0.1 && gap < 1) document.documentElement.style.setProperty("--behind-root", `${(gap - 0.04).toFixed(3)}em`);
}
