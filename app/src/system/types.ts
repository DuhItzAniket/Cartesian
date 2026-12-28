/** Looks of the application, for the parts of the window that belong to the system. */
export interface Look {
  /** The choice in the settings; `system` follows the system. */
  readonly mode: "system" | "light" | "dark";
  /** What the page shows. */
  readonly dark: boolean;
  /** Colour of the page next to the bars of the system, `#rrggbb`. */
  readonly ground: string;
}

/** What the window of the application can do and a page in a browser cannot. */
export interface System {
  /** Picture of the window, where the system lets an application change it. */
  setLogo(colour: "ink" | "light"): void;
  /** Title bar, clock and symbols of the system in the colours that are readable on the page. */
  setLook(look: Look): void;
  /** Gives the Back button of Android to `handler`, or back to the system, which then leaves the application. */
  takeBack(handler: (() => void) | null): void;
}
