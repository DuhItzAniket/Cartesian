/** Pictures of the screen that must be seen while nothing is drawn, before their distance is taken as its pace. */
const ENOUGH = 6;
/** Late pictures one after the other after which the device is taken as too slow. */
const TOO_MANY = 3;
/** After so many milliseconds the finer picture is tried again. One short disturbance must not count for ever. */
const AGAIN = 4000;

/**
 * Decides whether the device keeps up while the picture moves. A picture is late if it takes much longer than the screen
 * takes at rest, so that a screen with 30 pictures per second is not mistaken for a slow device.
 */
export class Pace {
  #beat = Infinity;
  #seen = 0;
  #late = 0;
  #weakSince: number | null = null;

  /** Whether the pace of the screen is still to be measured, with `rested`. */
  get unknown(): boolean {
    return this.#seen < ENOUGH;
  }

  /** Milliseconds between two pictures of the screen while nothing was drawn. */
  rested(milliseconds: number): void {
    this.#seen++;
    this.#beat = Math.min(this.#beat, Math.max(4, milliseconds));
  }

  /** Milliseconds from a drawn picture to the next one of the screen, during a movement. */
  moved(milliseconds: number, now: number): void {
    const pace = this.#beat === Infinity ? 17 : Math.min(this.#beat, 50);
    this.#late = milliseconds > Math.max(25, 1.5 * pace) ? this.#late + 1 : 0;
    if (this.#late > TOO_MANY) this.#weakSince = now;
  }

  /** A movement begins. */
  begin(now: number): void {
    this.#late = 0;
    if (this.#weakSince !== null && now - this.#weakSince > AGAIN) this.#weakSince = null;
  }

  /** The moving picture should have less work. */
  get weak(): boolean {
    return this.#weakSince !== null;
  }
}
