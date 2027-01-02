// Data to start with. Only measured ones: nothing here is made up.
import { newData, type Data } from "./data.ts";

/** R. Boyle 1662: the length of the enclosed air in equal spaces of the tube, and its pressure in inches of mercury. */
export const boyle: Data = newData(
  [
    [48, 46, 44, 42, 40, 38, 36, 34, 32, 30, 28, 26, 24, 23, 22, 21, 20, 19, 18, 17, 16, 15, 14, 13, 12],
    [
      29.125, 30.5625, 31.9375, 33.5, 35.3125, 37, 39.3125, 41.625, 44.1875, 47.0625, 50.3125, 54.3125, 58.8125, 61.3125, 64.0625, 67.0625, 70.6875, 74.125, 77.875,
      82.75, 87.875, 93.0625, 100.4375, 107.8125, 117.5625,
    ],
  ],
  "Boyle 1662",
  ["volume", "pressure (inHg)"],
);
