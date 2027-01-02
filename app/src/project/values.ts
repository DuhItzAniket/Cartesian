// Values in project files: numbers, ranges and words, and the lines of one part.
import type { Section } from "../files/lines.ts";

export const NUMBER = "[-+]?(?:\\d+\\.?\\d*|\\.\\d+)(?:[eE][-+]?\\d+)?";
export const oneNumber = new RegExp(`^${NUMBER}$`);
const twoNumbers = new RegExp(`^(${NUMBER})\\s+to\\s+(${NUMBER})$`);

export function range(value: string): [number, number] | null {
  const match = twoNumbers.exec(value);
  if (!match) return null;
  const [low, high] = [Number(match[1]), Number(match[2])];
  return Number.isFinite(low) && Number.isFinite(high) && low < high && Number.isFinite(high - low) ? [low, high] : null;
}

/** So many numbers with spaces between them. */
export function numbers(value: string, count: number): number[] | null {
  const parts = value.split(/\s+/);
  const list = parts.map(Number);
  return parts.length === count && parts.every((p) => oneNumber.test(p)) && list.every(Number.isFinite) ? list : null;
}

/** One number between two bounds. */
export function within(value: string, least: number, most: number): number | null {
  const number = numbers(value, 1)?.[0];
  return number !== undefined && number >= least && number <= most ? number : null;
}

export const oneOf = <T extends string>(value: string, options: readonly T[]) => options.find((o) => o === value) ?? null;

export const either = (value: string, yes: string, no: string) => (value === yes ? true : value === no ? false : null);

/** Hands every line of a part to the function of its key, which answers whether the value makes sense. */
export function each(section: Section, notes: string[], keys: Record<string, (value: string) => boolean>): void {
  for (const { key, value, line } of section.entries) {
    const take = Object.hasOwn(keys, key) ? keys[key] : null;
    if (!take) notes.push(`Line ${line} was skipped: "${key.slice(0, 40)}" is not known here.`);
    else if (!take(value)) notes.push(`Line ${line} was skipped: "${key}" cannot be "${value.slice(0, 40)}".`);
  }
}
