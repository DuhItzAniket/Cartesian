import type { PictureView } from "../views.ts";
import { commands, few, tools } from "./commands.ts";
import SimulateDetails from "./SimulateDetails.svelte";
import SimulateSheet from "./SimulateSheet.svelte";
import SimulateView from "./SimulateView.svelte";

export const simulateView: PictureView = {
  Sheet: SimulateSheet,
  View: SimulateView,
  Controls: null,
  Details: SimulateDetails,
  Export: null,
  names: { sheet: "System and values", details: "Run", picture: "Run" },
  line: (session) => session.simulation.line,
  commands,
  tools,
  few,
};
