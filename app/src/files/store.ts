/** What stays on the device between two starts. Private windows may refuse it; then nothing is kept. */
export type Key = "settings" | "project" | "recent";

export function load(key: Key): string | null {
  try {
    return localStorage.getItem(`cartesian.${key}`);
  } catch {
    return null;
  }
}

export function keep(key: Key, value: string | null): void {
  try {
    if (value === null) localStorage.removeItem(`cartesian.${key}`);
    else localStorage.setItem(`cartesian.${key}`, value);
  } catch {
    // No room or no permission. The work goes on without a copy.
  }
}

export interface Recent {
  readonly name: string;
  /** Milliseconds since 1970. */
  readonly time: number;
  /** The whole project, because a page may not open a file again by its name. */
  readonly text: string;
}

const MOST_RECENT = 8;

export function recentFiles(): Recent[] {
  try {
    const list: unknown = JSON.parse(load("recent") ?? "[]");
    if (!Array.isArray(list)) return [];
    return list.filter((r): r is Recent => typeof r?.name === "string" && typeof r.text === "string" && Number.isFinite(r.time)).slice(0, MOST_RECENT);
  } catch {
    return [];
  }
}

export function addRecent(name: string, text: string): void {
  const others = recentFiles().filter((r) => r.name !== name);
  keep("recent", JSON.stringify([{ name, time: Date.now(), text }, ...others].slice(0, MOST_RECENT)));
}
