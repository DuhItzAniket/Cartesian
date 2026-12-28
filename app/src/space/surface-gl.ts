// Surfaces on the graphics card. A finished mesh is sent once; turning, moving and cutting only change a few numbers.
import { mapColour, surfaceColour, textOn, type Colours } from "../appearance/palettes.ts";
import type { Box, CutResult, PlotResult, SectionPlane, SurfaceResult, Triple } from "../engine/types.ts";
import type { Lines, Section } from "../project/space.ts";
import { highOf, lowOf, type Lens } from "./camera.ts";
import { inShares, joined, toShares } from "./section.ts";

/** One surface in the picture. */
export interface Surface {
  readonly id: number;
  readonly result: SurfaceResult;
  /** 1 to 6, the colour of the palette. */
  readonly colour: number;
  /** Colour by height instead of one colour. */
  readonly byHeight: boolean;
  /** 0 to 1. */
  readonly opacity: number;
  readonly lines: Lines;
  /** Distance of the contours in z. */
  readonly step: number;
  /** The result belongs to a former equation or value. */
  readonly stale: boolean;
}

/** Curve in which a surface meets the plane of the section. */
export interface CutLine {
  readonly id: number;
  /** Cells of the plotter. They are drawn solid, widened to the width of the line. */
  readonly enclosed: PlotResult | null;
  /** Segments of the mesh. They are drawn dotted if there are no cells, and fill the cut face. */
  readonly cut: CutResult | null;
}

export interface SurfaceScene {
  readonly lens: Lens;
  readonly surfaces: readonly Surface[];
  readonly section: Section | null;
  /** Corners of the plane in the box, drawn as a frame. */
  readonly outline: readonly Triple[];
  readonly plane: SectionPlane | null;
  readonly cuts: readonly CutLine[];
  readonly colours: Colours;
  /** Ends of straight lines, such as axes, in the coordinates of the equations. */
  readonly axes: readonly (readonly [Triple, Triple])[];
  /** Width of the cut line and of thin lines in units of the page. */
  readonly line: number;
  readonly thin: number;
  /** Values of z that belong to the lowest and the highest colour. */
  readonly heights: readonly [number, number];
  /** Distances of the grid lines on surfaces. */
  readonly grid: Triple;
  /** Lines of the hatching along one side of the box. */
  readonly hatch: number;
}

const HEAD = "#version 300 es\nprecision highp float;\nprecision highp int;\n";
/** A figure larger than the graphics card allows is drawn in parts: `uTile` enlarges and shifts one of them. */
const TILE = "uniform vec4 uTile;\nvec4 tiled(vec4 p) { return vec4(p.xy * uTile.xy + uTile.zw * p.w, p.z, p.w); }\n";

const meshVertex = `${HEAD}${TILE}
in vec3 aPlace; in vec3 aNormal;
uniform mat4 uMatrix; uniform vec3 uStretch;
out vec3 vShare; out vec3 vNormal;
void main() {
  vShare = aPlace;
  vNormal = aNormal / uStretch;
  gl_Position = tiled(uMatrix * vec4(aPlace, 1.0));
}`;

const meshFragment = `${HEAD}
in vec3 vShare; in vec3 vNormal;
uniform vec3 uLamp, uEye;
uniform vec4 uColour, uLines;       // colour and opacity; colour and strength of the lines
uniform sampler2D uMap;
uniform bool uByHeight, uHatched, uPlain;
uniform vec4 uHeights;              // z at the lower and upper end of the box, then of the colours
uniform float uStep, uWidth, uShading;
uniform vec2 uEnds;                 // lowest and highest point of the surface, in contours
uniform vec3 uLow, uSide, uGrid;    // the box, and distances of the grid lines, 0 for none
uniform vec4 uCut, uHatch;          // hidden where dot(uCut.xyz, share) > uCut.w; direction of the hatching
out vec4 colour;
float line(float q, float width) {
  float away = abs(fract(q - 0.5) - 0.5) / max(fwidth(q), 1e-9);
  return 1.0 - smoothstep(width - 0.5, width + 0.5, away);
}
void main() {
  float z = mix(uHeights.x, uHeights.y, vShare.z);
  float q = z / uStep;
  vec3 g = (uLow + vShare * uSide) / max(uGrid, vec3(1e-30));
  float contour = uStep > 0.0 ? line(q, uWidth) : 0.0;
  // Where the surface is level, everything would be a line.
  float level = fwidth(q);
  contour *= 1.0 - smoothstep(0.25, 0.5, level);
  // A contour at the height of the summit or of the lowest point shrinks to a point there and would be seen as a speck.
  float nearest = floor(q + 0.5);
  if (nearest > uEnds.y - 0.02 || nearest < uEnds.x + 0.02) contour = 0.0;
  vec3 grid = vec3(line(g.x, uWidth), line(g.y, uWidth), line(g.z, uWidth)) * step(vec3(1e-29), uGrid);
  if (dot(uCut.xyz, uCut.xyz) > 0.0 && dot(uCut.xyz, vShare) > uCut.w) discard;
  if (uHatched) {
    float h = line(dot(uHatch.xyz, vShare), uWidth);
    colour = vec4(mix(uColour.rgb, uLines.rgb, 0.85 * h), 1.0);
    return;
  }
  if (uPlain) { colour = vec4(uLines.rgb * uLines.a, uLines.a); return; }
  vec3 n = normalize(vNormal);
  if (dot(n, uEye) < 0.0) n = -n;
  float light = 0.5 + 0.5 * dot(n, uLamp);
  float shade = mix(1.0, 0.44 + 0.66 * light * light, uShading);
  vec3 base = uColour.rgb;
  if (uByHeight) base = texture(uMap, vec2(clamp((z - uHeights.z) / (uHeights.w - uHeights.z), 0.0, 1.0) * 0.996 + 0.002, 0.5)).rgb;
  float drawn = max(contour, max(grid.x, max(grid.y, grid.z))) * uLines.a;
  vec3 seen = mix(min(base * shade, vec3(1.0)), uLines.rgb, drawn);
  float cover = mix(uColour.a, 1.0, drawn);
  colour = vec4(seen * cover, cover);
}`;

/** Lines with a width: every segment becomes a rectangle on the screen. */
const lineVertex = `${HEAD}${TILE}
in vec3 aFrom; in vec3 aTo; in float aWay;
uniform mat4 uMatrix; uniform vec2 uSize; uniform vec3 uReach; uniform float uWidth, uNearer;
out float vWay; out vec3 vShare;
void main() {
  vec4 a = uMatrix * vec4(aFrom, 1.0), b = uMatrix * vec4(aTo, 1.0);
  vec2 p = a.xy / a.w * uSize * 0.5, q = b.xy / b.w * uSize * 0.5;
  vec2 along = q - p; float far = length(along);
  along = far > 1e-6 ? along / far : vec2(1.0, 0.0);
  float end = float(gl_VertexID & 1), side = float((gl_VertexID >> 1) & 1) * 2.0 - 1.0;
  vec4 at = end > 0.5 ? b : a;
  vec2 shift = (vec2(-along.y, along.x) * side + along * (end * 2.0 - 1.0) * 0.4) * uWidth * 0.5;
  at.xy += shift / uSize * 2.0 * at.w;
  at.z -= uNearer * at.w;
  // Pixels in the middle of the box, so that the dots stay where they are while the picture turns.
  vWay = (aWay + end * length(aTo - aFrom) / sqrt(3.0)) * length(uReach); vShare = end > 0.5 ? aTo : aFrom;
  gl_Position = tiled(at);
}`;

const lineFragment = `${HEAD}
in float vWay; in vec3 vShare;
uniform vec4 uColour; uniform float uDots; uniform bool uInside;
out vec4 colour;
void main() {
  if (uInside && (any(lessThan(vShare, vec3(-1e-4))) || any(greaterThan(vShare, vec3(1.0001))))) discard;
  if (uDots > 0.0 && fract(vWay / uDots) > 0.5) discard;
  colour = uColour;
}`;

/** Undecided cells of the plotter in the plane of the section, each widened by the same number of pixels. */
const cellVertex = `${HEAD}${TILE}
in uvec2 aCell;
uniform mat4 uMatrix; uniform vec2 uSize; uniform float uWidth, uNearer;
uniform vec3 uOrigin, uRight, uUp;
out float vWay; out vec3 vShare;
void main() {
  vec2 corner = vec2(gl_VertexID & 1, (gl_VertexID >> 1) & 1);
  vec2 cell = vec2(aCell);
  vec3 middle = uOrigin + (cell.x + 0.5) * uRight + (cell.y + 0.5) * uUp;
  vShare = middle; vWay = 0.0;
  vec3 place = uOrigin + (cell.x + corner.x) * uRight + (cell.y + corner.y) * uUp;
  vec4 at = uMatrix * vec4(place, 1.0), centre = uMatrix * vec4(middle, 1.0);
  vec2 way = (at.xy / at.w - centre.xy / centre.w) * uSize;
  // Outward in both directions of the screen, so that a cell seen on edge keeps the width of the line.
  vec4 across = uMatrix * vec4(middle + uRight, 1.0);
  vec2 along = (across.xy / across.w - centre.xy / centre.w) * uSize;
  along = length(along) > 1e-6 ? normalize(along) : vec2(1.0, 0.0);
  vec2 normal = vec2(-along.y, along.x);
  vec2 sides = vec2(corner.x * 2.0 - 1.0, dot(way, normal) < 0.0 ? -1.0 : 1.0);
  at.xy += (along * sides.x + normal * sides.y) * uWidth * 0.5 / uSize * 2.0 * at.w;
  at.z -= uNearer * at.w;
  gl_Position = tiled(at);
}`;

interface Program {
  readonly program: WebGLProgram;
  readonly at: Readonly<Record<string, WebGLUniformLocation>>;
}

interface Sent {
  readonly array: WebGLVertexArrayObject;
  readonly buffers: WebGLBuffer[];
  readonly count: number;
}

/** Thrown if the device draws no pictures in space. */
export class NoGraphics extends Error {}

type Rgba = readonly [number, number, number, number];
const rgba = (hex: string, alpha = 1): Rgba => [Number.parseInt(hex.slice(1, 3), 16) / 255, Number.parseInt(hex.slice(3, 5), 16) / 255, Number.parseInt(hex.slice(5, 7), 16) / 255, alpha];

export class SurfacePainter {
  readonly canvas: HTMLCanvasElement;
  readonly #g: WebGL2RenderingContext;
  readonly #mesh: Program;
  readonly #line: Program;
  readonly #cell: Program;
  readonly #map: WebGLTexture;
  #mapOf = "";
  /** Meshes, edges, cuts and cells that are on the card, by the result to which they belong. */
  readonly #sent = new Map<object, Map<string, Sent>>();
  readonly #moving: WebGLBuffer;
  readonly #most: number;
  /** So many pixels are drawn for one, on each side. */
  readonly #finer: number;

  constructor(canvas: HTMLCanvasElement) {
    this.canvas = canvas;
    // Where the processor draws in place of a graphics card, smooth edges cost most of the time. There they come from a
    // larger picture at rest, and a moving picture does without.
    const wanted = { stencil: true, premultipliedAlpha: true };
    const fast = canvas.getContext("webgl2", { ...wanted, antialias: true, failIfMajorPerformanceCaveat: true });
    const g = fast ?? canvas.getContext("webgl2", { ...wanted, antialias: false });
    this.#finer = fast ? 1 : 2;
    if (!g || g.isContextLost()) throw new NoGraphics("This device offers no WebGL2.");
    this.#g = g;
    this.#mesh = program(g, meshVertex, meshFragment, ["aPlace", "aNormal"]);
    this.#line = program(g, lineVertex, lineFragment, ["aFrom", "aTo", "aWay"]);
    this.#cell = program(g, cellVertex, lineFragment, ["aCell"]);
    this.#map = g.createTexture();
    this.#moving = g.createBuffer();
    this.#most = Math.min(4096, g.getParameter(g.MAX_RENDERBUFFER_SIZE) as number);
  }

  /** Gives the memory of the card back. */
  dispose(): void {
    this.#g.getExtension("WEBGL_lose_context")?.loseContext();
  }

  /** Draws the scene with so many pixels per unit of the page. */
  draw(scene: SurfaceScene, wanted: number, moving = false): void {
    const { width, height } = scene.lens.size;
    const ratio = moving ? wanted : wanted * this.#finer;
    const [w, h] = [Math.max(1, Math.round(width * ratio)), Math.max(1, Math.round(height * ratio))];
    this.#part(scene, ratio, [w, h], [0, 0], [w, h]);
    this.#forget(scene);
  }

  /** Draws a figure of any size part by part into another canvas. */
  drawInto(target: CanvasRenderingContext2D, scene: SurfaceScene, ratio: number): void {
    const { width, height } = scene.lens.size;
    const k = this.#finer;
    const whole: [number, number] = [Math.round(width * ratio), Math.round(height * ratio)];
    const side = Math.min(1024, Math.floor(this.#most / k));
    target.imageSmoothingQuality = "high";
    for (let y = 0; y < whole[1]; y += side) {
      for (let x = 0; x < whole[0]; x += side) {
        const size: [number, number] = [Math.min(side, whole[0] - x), Math.min(side, whole[1] - y)];
        this.#part(scene, k * ratio, [k * whole[0], k * whole[1]], [k * x, k * y], [k * size[0], k * size[1]]);
        target.drawImage(this.canvas, 0, 0, k * size[0], k * size[1], x, y, ...size);
      }
    }
  }

  #part(scene: SurfaceScene, ratio: number, [w, h]: [number, number], [x, y]: [number, number], [pw, ph]: [number, number]): void {
    const g = this.#g;
    if (this.canvas.width !== pw || this.canvas.height !== ph) [this.canvas.width, this.canvas.height] = [pw, ph];
    // From the whole picture, -1 to 1, to one part of it.
    const tile = [w / pw, h / ph, (w - 2 * x) / pw - 1, 1 - (h - 2 * y) / ph] as const;
    g.viewport(0, 0, pw, ph);
    g.clearColor(0, 0, 0, 0);
    g.clearStencil(0);
    g.stencilMask(255);
    g.depthMask(true);
    g.clear(g.COLOR_BUFFER_BIT | g.DEPTH_BUFFER_BIT | g.STENCIL_BUFFER_BIT);
    g.enable(g.DEPTH_TEST);
    g.depthFunc(g.LEQUAL);
    g.enable(g.BLEND);
    g.blendFunc(g.ONE, g.ONE_MINUS_SRC_ALPHA);
    const frame: Frame = { lens: scene.lens, tile, size: [w, h], ratio };

    const solid = scene.surfaces.filter((s) => s.opacity === 1);
    const clear = scene.surfaces.filter((s) => s.opacity < 1);
    for (const s of solid) this.#surface(scene, frame, s);
    for (const s of scene.surfaces) this.#face(scene, frame, s);
    this.#lines(scene, frame);
    // What lies behind the transparent ones is drawn already. Of each one first the sides that look away.
    g.depthMask(false);
    g.enable(g.CULL_FACE);
    for (const s of clear) {
      for (const side of [g.FRONT, g.BACK]) {
        g.cullFace(side);
        this.#surface(scene, frame, s);
      }
    }
    g.disable(g.CULL_FACE);
    g.depthMask(true);
  }

  /** Sets everything that belongs to a surface. Returns the plane at which it is cut off, in shares of its box. */
  #ready(scene: SurfaceScene, frame: Frame, s: Surface): Cut | null {
    const g = this.#g;
    const { lens, colours, section } = scene;
    const { box } = s.result.settings;
    const { at } = this.#mesh;
    const base = s.stale ? colours.edge : surfaceColour(s.colour, colours);
    const ink = textOn(s.byHeight ? colours.mapHigh : base, colours);
    g.useProgram(this.#mesh.program);
    g.uniformMatrix4fv(at.uMatrix, false, lens.matrix(box));
    g.uniform4f(at.uTile, ...frame.tile);
    g.uniform3f(at.uStretch, ...lens.stretch);
    g.uniform3f(at.uLamp, ...lens.lamp);
    g.uniform3f(at.uEye, ...lens.eye);
    g.uniform4f(at.uColour, ...rgba(base, s.opacity));
    g.uniform4f(at.uLines, ...rgba(ink, s.stale || s.lines === "none" ? 0 : s.lines === "contours" ? 0.8 : 0.5));
    this.#useMap(colours);
    const byHeight = s.byHeight && !s.stale;
    g.uniform1i(at.uByHeight, Number(byHeight));
    g.uniform1f(at.uShading, byHeight ? 0.6 : 1);
    g.uniform4f(at.uHeights, box.zMin, box.zMax, ...scene.heights);
    g.uniform1f(at.uStep, s.lines === "contours" ? s.step : 0);
    g.uniform1f(at.uWidth, 0.55 * frame.ratio * scene.thin);
    const { bounds } = s.result.facts;
    g.uniform2f(at.uEnds, bounds ? bounds.zMin / s.step : 0, bounds ? bounds.zMax / s.step : 0);
    g.uniform3f(at.uLow, ...lowOf(box));
    g.uniform3f(at.uSide, box.xMax - box.xMin, box.yMax - box.yMin, box.zMax - box.zMin);
    g.uniform3f(at.uGrid, ...(s.lines === "grid" ? scene.grid : ([0, 0, 0] as const)));
    g.uniform1i(at.uHatched, 0);
    g.uniform1i(at.uPlain, 0);
    const cutting = section && section.hide !== "nothing" ? inShares(section.normal, section.offset, box) : null;
    const sign = section?.hide === "below" ? -1 : 1;
    if (cutting) g.uniform4f(at.uCut, sign * cutting[0], sign * cutting[1], sign * cutting[2], sign * cutting[3]);
    else g.uniform4f(at.uCut, 0, 0, 0, 0);
    return cutting;
  }

  #surface(scene: SurfaceScene, frame: Frame, s: Surface): void {
    const g = this.#g;
    if (s.result.triangles.length === 0) return;
    this.#ready(scene, frame, s);
    const mesh = this.#send(s.result, "mesh", () => this.#sendMesh(s.result));
    g.bindVertexArray(mesh.array);
    const triangles = s.lines === "triangles" && !s.stale;
    // Room for the lines of the triangles, which have the same depth.
    if (triangles) {
      g.enable(g.POLYGON_OFFSET_FILL);
      g.polygonOffset(1, 1);
    }
    g.drawElements(g.TRIANGLES, mesh.count, g.UNSIGNED_INT, 0);
    if (triangles) {
      g.disable(g.POLYGON_OFFSET_FILL);
      const edges = this.#send(s.result, "edges", () => this.#sendEdges(s.result));
      g.uniform1i(this.#mesh.at.uPlain, 1);
      g.bindVertexArray(edges.array);
      g.drawElements(g.LINES, edges.count, g.UNSIGNED_INT, 0);
    }
    g.bindVertexArray(null);
  }

  /**
   * Fills the inside of the cut line: triangles from one point to all segments turn every pixel over; what was turned an
   * odd number of times lies inside.
   */
  #face(scene: SurfaceScene, frame: Frame, s: Surface): void {
    const g = this.#g;
    const { colours, section } = scene;
    const cut = scene.cuts.find((c) => c.id === s.id)?.cut;
    if (!section?.hatch || section.hide === "nothing" || !cut?.area || s.stale) return;
    const plane = this.#ready(scene, frame, s)!;
    const { at } = this.#mesh;
    const fan = this.#send(cut, "fan", () => {
      const { segments } = cut;
      const places = new Float32Array((segments.length / 6) * 9);
      for (let i = 0, k = 0; i < segments.length; i += 6, k += 9) {
        places.set(segments.subarray(0, 3), k);
        places.set(segments.subarray(i, i + 6), k + 3);
      }
      return this.#sendPlaces(places);
    });
    g.uniform4f(at.uCut, 0, 0, 0, 0);
    g.uniform1i(at.uPlain, 0);
    g.uniform1i(at.uHatched, 1);
    g.uniform4f(at.uColour, ...rgba(colours.raised));
    g.uniform4f(at.uLines, ...rgba(colours.ink));
    // Lines in the plane, in another direction for every colour.
    const largest = [0, 1, 2].reduce((a, b) => (Math.abs(plane[a]) >= Math.abs(plane[b]) ? a : b));
    const along: [number, number, number] = [scene.hatch, s.colour % 2 ? scene.hatch : -scene.hatch, scene.hatch];
    along[largest] = 0;
    g.uniform4f(at.uHatch, ...along, 0);
    g.bindVertexArray(fan.array);
    g.enable(g.STENCIL_TEST);
    g.clear(g.STENCIL_BUFFER_BIT);
    g.disable(g.DEPTH_TEST);
    g.colorMask(false, false, false, false);
    g.stencilFunc(g.ALWAYS, 0, 255);
    g.stencilOp(g.KEEP, g.KEEP, g.INVERT);
    g.drawArrays(g.TRIANGLES, 0, fan.count);
    g.colorMask(true, true, true, true);
    g.enable(g.DEPTH_TEST);
    g.stencilFunc(g.NOTEQUAL, 0, 255);
    g.stencilOp(g.KEEP, g.KEEP, g.ZERO);
    g.drawArrays(g.TRIANGLES, 0, fan.count);
    g.disable(g.STENCIL_TEST);
    g.bindVertexArray(null);
  }

  #lines(scene: SurfaceScene, frame: Frame): void {
    const { lens, colours, outline, section, plane, axes } = scene;
    const { box } = lens;
    const straight = (points: readonly Triple[], closed: boolean) => {
      const list = points.map((p) => toShares(box, p));
      if (closed && list.length > 0) list.push(list[0]);
      return list.slice(1).flatMap((p, i) => [...list[i], ...p, 0]);
    };
    this.#ribbons(frame, box, straight(outline, true), { colour: colours.ink, width: 1.5 * scene.thin, dots: 0, inside: false, nearer: 0.002 });
    this.#ribbons(frame, box, axes.flatMap((a) => straight(a, false)), { colour: colours.axis, width: 1.5 * scene.thin, dots: 0, inside: false, nearer: 0 });
    if (!section || !plane) return;
    for (const { enclosed, cut } of scene.cuts) {
      if (enclosed) this.#cells(scene, frame, enclosed, plane);
      else if (cut) {
        const line = this.#send(cut, "line", () => {
          const values: number[] = [];
          for (const way of joined(cut)) {
            let length = 0;
            for (let i = 0; i + 1 < way.length; i++) {
              const [a, b] = [way[i], way[i + 1]];
              values.push(...a, ...b, length);
              length += Math.hypot(b[0] - a[0], b[1] - a[1], b[2] - a[2]) / Math.sqrt(3);
            }
          }
          return this.#sendLines(new Float32Array(values));
        });
        this.#ribbon(frame, cut.settings.box, line, { colour: colours[`curve${section.colour}` as "curve1"], width: scene.line, dots: 2.4 * scene.line, inside: false, nearer: 0.004 });
      }
    }
  }

  #cells(scene: SurfaceScene, frame: Frame, plot: PlotResult, plane: SectionPlane): void {
    const g = this.#g;
    const { lens, colours, section } = scene;
    const { view, depth } = plot.settings;
    const n = 2 ** depth;
    const cells = this.#send(plot, "cells", () => this.#sendCells(plot.cells));
    const [low, high] = [lowOf(lens.box), highOf(lens.box)];
    const share = (v: Triple, factor: number): Triple => [(v[0] / (high[0] - low[0])) * factor, (v[1] / (high[1] - low[1])) * factor, (v[2] / (high[2] - low[2])) * factor];
    const start = [0, 1, 2].map((d) => plane.origin[d] + view.xMin * plane.u[d] + view.yMin * plane.v[d]) as unknown as Triple;
    const { at } = this.#cell;
    g.useProgram(this.#cell.program);
    this.#lineNumbers(this.#cell, frame, lens.box, { colour: colours[`curve${section!.colour}` as "curve1"], width: scene.line, dots: 0, inside: true, nearer: 0.004 });
    g.uniform3f(at.uOrigin, ...toShares(lens.box, start));
    g.uniform3f(at.uRight, ...share(plane.u, (view.xMax - view.xMin) / n));
    g.uniform3f(at.uUp, ...share(plane.v, (view.yMax - view.yMin) / n));
    g.bindVertexArray(cells.array);
    g.drawElements(g.TRIANGLES, cells.count, g.UNSIGNED_INT, 0);
    g.bindVertexArray(null);
  }

  #lineNumbers({ at }: Program, frame: Frame, box: Box, { colour, width, dots, inside, nearer }: Stroke): void {
    const g = this.#g;
    g.uniformMatrix4fv(at.uMatrix, false, frame.lens.matrix(box));
    g.uniform4f(at.uTile, ...frame.tile);
    g.uniform2f(at.uSize, ...frame.size);
    const { stretch, scale } = frame.lens;
    const reach = (low: number, high: number, d: number) => (high - low) * stretch[d] * scale * frame.ratio;
    if (at.uReach) g.uniform3f(at.uReach, reach(box.xMin, box.xMax, 0), reach(box.yMin, box.yMax, 1), reach(box.zMin, box.zMax, 2));
    g.uniform1f(at.uWidth, width * frame.ratio);
    g.uniform1f(at.uNearer, nearer);
    g.uniform4f(at.uColour, ...rgba(colour));
    g.uniform1f(at.uDots, dots * frame.ratio);
    g.uniform1i(at.uInside, Number(inside));
  }

  #ribbon(frame: Frame, box: Box, sent: Sent, stroke: Stroke): void {
    const g = this.#g;
    g.useProgram(this.#line.program);
    this.#lineNumbers(this.#line, frame, box, stroke);
    g.bindVertexArray(sent.array);
    g.drawElements(g.TRIANGLES, sent.count, g.UNSIGNED_INT, 0);
    g.bindVertexArray(null);
  }

  /** Lines that change with every picture. */
  #ribbons(frame: Frame, box: Box, values: number[], stroke: Stroke): void {
    if (values.length === 0) return;
    const sent = this.#sendLines(new Float32Array(values), this.#moving);
    this.#ribbon(frame, box, sent, stroke);
    this.#g.deleteVertexArray(sent.array);
    this.#g.deleteBuffer(sent.buffers[1]);
  }

  // Sending ------------------------------------------------------------------------------------------

  #send(owner: object, name: string, make: () => Sent): Sent {
    const all = this.#sent.get(owner) ?? new Map<string, Sent>();
    this.#sent.set(owner, all);
    const sent = all.get(name) ?? make();
    all.set(name, sent);
    return sent;
  }

  /** Deletes what belongs to no part of the scene. */
  #forget(scene: SurfaceScene): void {
    const used = new Set<object | null>([...scene.surfaces.map((s) => s.result), ...scene.cuts.flatMap((c) => [c.cut, c.enclosed])]);
    for (const [owner, all] of this.#sent) {
      if (used.has(owner)) continue;
      for (const { array, buffers } of all.values()) {
        this.#g.deleteVertexArray(array);
        buffers.forEach((b) => this.#g.deleteBuffer(b));
      }
      this.#sent.delete(owner);
    }
  }

  #buffer(data: Float32Array | Uint32Array | Uint16Array, elements = false, use?: WebGLBuffer): WebGLBuffer {
    const g = this.#g;
    const target = elements ? g.ELEMENT_ARRAY_BUFFER : g.ARRAY_BUFFER;
    const buffer = use ?? g.createBuffer();
    g.bindBuffer(target, buffer);
    g.bufferData(target, data, use ? g.STREAM_DRAW : g.STATIC_DRAW);
    return buffer;
  }

  #array(fill: () => WebGLBuffer[], count: number): Sent {
    const g = this.#g;
    const array = g.createVertexArray();
    g.bindVertexArray(array);
    const buffers = fill();
    g.bindVertexArray(null);
    return { array, buffers, count };
  }

  #numbers(index: number, size: number, stride = 0, start = 0): void {
    const g = this.#g;
    g.enableVertexAttribArray(index);
    g.vertexAttribPointer(index, size, g.FLOAT, false, stride, start);
  }

  #sendMesh({ positions, normals, triangles }: SurfaceResult): Sent {
    return this.#array(() => {
      const places = this.#buffer(positions);
      this.#numbers(0, 3);
      const directions = this.#buffer(normals);
      this.#numbers(1, 3);
      return [places, directions, this.#buffer(triangles, true)];
    }, triangles.length);
  }

  #sendEdges({ positions, triangles }: SurfaceResult): Sent {
    // Every edge inside the surface belongs to two triangles and is sent twice.
    const edges = new Uint32Array(2 * triangles.length);
    for (let i = 0, k = 0; i < triangles.length; i += 3) {
      const [a, b, c] = [triangles[i], triangles[i + 1], triangles[i + 2]];
      for (const v of [a, b, b, c, c, a]) edges[k++] = v;
    }
    return this.#array(() => {
      const places = this.#buffer(positions);
      this.#numbers(0, 3);
      return [places, this.#buffer(edges, true)];
    }, edges.length);
  }

  #sendPlaces(places: Float32Array): Sent {
    return this.#array(() => {
      const buffer = this.#buffer(places);
      this.#numbers(0, 3);
      return [buffer];
    }, places.length / 3);
  }

  /**
   * Two triangles for each of so many rectangles. All four corners carry the same numbers, and the shader finds their
   * places. Drawing one rectangle many times instead is slow on some cards, and where the processor draws.
   */
  #rectangles(count: number): WebGLBuffer {
    const indices = new Uint32Array(6 * count);
    for (let i = 0; i < count; i++) indices.set([4 * i, 4 * i + 1, 4 * i + 2, 4 * i + 2, 4 * i + 1, 4 * i + 3], 6 * i);
    return this.#buffer(indices, true);
  }

  #sendLines(values: Float32Array, use?: WebGLBuffer): Sent {
    const count = values.length / 7;
    const corners = new Float32Array(4 * values.length);
    for (let i = 0; i < count; i++) for (let k = 0; k < 4; k++) corners.set(values.subarray(7 * i, 7 * i + 7), 28 * i + 7 * k);
    return this.#array(() => {
      const buffer = this.#buffer(corners, false, use);
      this.#numbers(0, 3, 28, 0);
      this.#numbers(1, 3, 28, 12);
      this.#numbers(2, 1, 28, 24);
      return [buffer, this.#rectangles(count)];
    }, 6 * count);
  }

  #sendCells(cells: Uint16Array): Sent {
    const g = this.#g;
    const count = cells.length / 2;
    const corners = new Uint16Array(4 * cells.length);
    for (let i = 0; i < count; i++) for (let k = 0; k < 4; k++) corners.set(cells.subarray(2 * i, 2 * i + 2), 8 * i + 2 * k);
    return this.#array(() => {
      const buffer = this.#buffer(corners);
      g.enableVertexAttribArray(0);
      g.vertexAttribIPointer(0, 2, g.UNSIGNED_SHORT, 0, 0);
      return [buffer, this.#rectangles(count)];
    }, 6 * count);
  }

  #useMap(colours: Colours): void {
    const g = this.#g;
    g.activeTexture(g.TEXTURE0);
    g.bindTexture(g.TEXTURE_2D, this.#map);
    const key = colours.mapLow + colours.mapHigh;
    if (key === this.#mapOf) return;
    this.#mapOf = key;
    const bytes = new Uint8Array(1024);
    for (let i = 0; i < 256; i++) bytes.set(rgba(mapColour(i / 255, colours)).map((v) => Math.round(255 * v)), 4 * i);
    g.texImage2D(g.TEXTURE_2D, 0, g.RGBA, 256, 1, 0, g.RGBA, g.UNSIGNED_BYTE, bytes);
    g.texParameteri(g.TEXTURE_2D, g.TEXTURE_MIN_FILTER, g.LINEAR);
    g.texParameteri(g.TEXTURE_2D, g.TEXTURE_WRAP_S, g.CLAMP_TO_EDGE);
    g.texParameteri(g.TEXTURE_2D, g.TEXTURE_WRAP_T, g.CLAMP_TO_EDGE);
  }
}

interface Frame {
  readonly lens: Lens;
  readonly tile: readonly [number, number, number, number];
  readonly size: readonly [number, number];
  readonly ratio: number;
}
type Cut = readonly [number, number, number, number];
interface Stroke {
  readonly colour: string;
  readonly width: number;
  /** Length of a dot and the gap after it in units of the page, 0 for a solid line. */
  readonly dots: number;
  /** Leave out what lies outside the box. */
  readonly inside: boolean;
  /** So much depth in front of what lies at the same place. */
  readonly nearer: number;
}

function program(g: WebGL2RenderingContext, vertex: string, fragment: string, inputs: readonly string[]): Program {
  const made = g.createProgram();
  for (const [kind, source] of [[g.VERTEX_SHADER, vertex], [g.FRAGMENT_SHADER, fragment]] as const) {
    const shader = g.createShader(kind);
    if (!shader) throw new NoGraphics("The graphics card was lost.");
    g.shaderSource(shader, source);
    g.compileShader(shader);
    g.attachShader(made, shader);
  }
  inputs.forEach((name, i) => g.bindAttribLocation(made, i, name));
  g.linkProgram(made);
  if (!g.getProgramParameter(made, g.LINK_STATUS)) {
    const logs = (g.getAttachedShaders(made) ?? []).map((s) => g.getShaderInfoLog(s));
    throw new NoGraphics(`The graphics card refused a program: ${[g.getProgramInfoLog(made), ...logs].filter(Boolean).join(" ")}`);
  }
  const at: Record<string, WebGLUniformLocation> = {};
  for (let i = 0; i < (g.getProgramParameter(made, g.ACTIVE_UNIFORMS) as number); i++) {
    const { name } = g.getActiveUniform(made, i)!;
    at[name] = g.getUniformLocation(made, name)!;
  }
  return { program: made, at };
}
