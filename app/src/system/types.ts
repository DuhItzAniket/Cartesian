/** Looks of the application, for the parts of the window that belong to the system. */
export interface Look {
  /** The choice in the settings; `system` follows the system. */
  readonly mode: "system" | "light" | "dark";
  /** White is easier to read on `ground` than black. With own colours that need not follow from the mode. */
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
  /** Gives the Back button of Android to `close`. If that returns false, nothing was open and the application is left. */
  takeBack(close: () => boolean): void;
}
