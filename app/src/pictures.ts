// The pictures of a project and which of them the user can open.
import * as data from "./data/commands.ts";
import type { IconName } from "./parts/icons.ts";
import { pictures, type Picture } from "./project/project.ts";
import * as simulate from "./simulate/commands.ts";

export const pictureNames: Readonly<Record<Picture, string>> = { plane: "Plane", space: "Space", simulate: "Simulate", data: "Data" };
export const pictureIcons: Readonly<Record<Picture, IconName>> = { plane: "graph", space: "cube", simulate: "simulate", data: "data" };

/** A picture whose view does not work yet has no tab and no command, and a file that names it opens in the plane. */
const isReady = (picture: Picture): boolean => (picture === "simulate" ? simulate.ready : picture === "data" ? data.ready : true);
export const openPictures: readonly Picture[] = pictures.filter(isReady);
export const shownPicture = (picture: Picture): Picture => (isReady(picture) ? picture : "plane");
