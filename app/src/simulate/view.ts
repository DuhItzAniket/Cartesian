import type { PictureView } from "../views.ts";
import { commands, few, tools } from "./commands.ts";
import SimulateDetails from "./SimulateDetails.svelte";
import SimulateExport from "./SimulateExport.svelte";
import SimulateSheet from "./SimulateSheet.svelte";
import SimulateView from "./SimulateView.svelte";
import SystemExamples from "./SystemExamples.svelte";
import Transport from "./Transport.svelte";

export const simulateView: PictureView = {
  Sheet: SimulateSheet,
  View: SimulateView,
  Controls: Transport,
  Details: SimulateDetails,
  Export: SimulateExport,
  Examples: SystemExamples,
  isEmpty: (session) => session.simulation.lines.length === 0,
  names: { sheet: "System and values", details: "Run", picture: "Run" },
  line: (session) => session.simulation.calmLine,
  commands,
  tools,
  few,
};
