import type { PictureView } from "../views.ts";
import { commands, few, tools } from "./commands.ts";
import DataDetails from "./DataDetails.svelte";
import DataExport from "./DataExport.svelte";
import DataSheet from "./DataSheet.svelte";
import DataView from "./DataView.svelte";

export const dataView: PictureView = {
  Sheet: DataSheet,
  View: DataView,
  Controls: null,
  Details: DataDetails,
  Export: DataExport,
  isEmpty: (session) => session.project.data === null,
  names: { sheet: "Data and laws", details: "Law", picture: "Data" },
  line: (session) => session.laws.line,
  commands,
  tools,
  few,
};
