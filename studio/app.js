/* Project Cartesian: interactive Studio (ES2022 + Canvas, no dependencies).
 *
 * Everything drawn by Labs 1-6 is computed in this file, in JavaScript, and is a preview of the ideas
 * implemented by the native engines, not output of those engines.  When the page is served by
 * studio/server.py it also calls the local API; every such result is shown with the name of the engine
 * that produced it.  See the "Engine Interface" section.
 */

(() => {
  "use strict";

  // -------------------------------------------------------------------------
  // Shared Canvas & Math Helpers
  // -------------------------------------------------------------------------

  function syncCanvasSize(canvas) {
    const rect = canvas.getBoundingClientRect();
    const w = Math.floor(rect.width);
    const h = Math.floor(rect.height);
    if (w <= 0 || h <= 0) {
      return null;
    }
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const targetW = Math.floor(w * dpr);
    const targetH = Math.floor(h * dpr);
    if (canvas.width !== targetW || canvas.height !== targetH) {
      canvas.width = targetW;
      canvas.height = targetH;
    }
    const ctx = canvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    return { ctx, w, h };
  }

  function clamp(v, lo, hi) {
    return Math.max(lo, Math.min(hi, v));
  }

  /**
   * Implicate tokens of a constant, following CartesianMathTokenizer.encode_float: an integer token only
   * for exact integers in [-16, 16], otherwise four tokens with a 4-digit mantissa.  Magnitudes that
   * round to zero at the smallest exponent (below 5e-10) are shown as INT:0; larger ones than the
   * vocabulary can express do not occur in this page.
   */
  function toImplicateNumTokens(val) {
    if (Number.isInteger(val) && Math.abs(val) <= 16) {
      return `INT:${val === 0 ? 0 : val}`;
    }
    const sign = val >= 0 ? "F:+" : "F:-";
    const aval = Math.abs(val);
    let exp = clamp(Math.floor(Math.log10(aval)), -6, 6);
    let digits = Math.round((aval / Math.pow(10, exp)) * 1000);
    if (digits === 0) return "INT:0";
    if (digits >= 10000) {
      exp += 1; // 9.9996 rounds to 10.00, which is 1.000e+1
      digits = 1000;
    }
    const mh = String(Math.floor(digits / 100)).padStart(2, "0");
    const ml = String(digits % 100).padStart(2, "0");
    const expStr = exp >= 0 ? `+${exp}` : `${exp}`;
    return `${sign} MH:${mh} ML:${ml} E:${expStr}`;
  }

  function drawCartesianGrid(ctx, w, h, xMin, xMax, yMin, yMax) {
    const toSx = (x) => ((x - xMin) / (xMax - xMin)) * w;
    const toSy = (y) => ((yMax - y) / (yMax - yMin)) * h;

    const span = xMax - xMin;
    const rawStep = span / 8;
    const pow10 = Math.pow(10, Math.floor(Math.log10(rawStep)));
    const norm = rawStep / pow10;
    const step = (norm < 1.5 ? 1 : norm < 3.5 ? 2 : norm < 7.5 ? 5 : 10) * pow10;

    ctx.lineWidth = 1;
    ctx.strokeStyle = "rgba(148, 163, 184, 0.11)";
    ctx.beginPath();
    const xStart = Math.ceil(xMin / step) * step;
    for (let x = xStart; x <= xMax + 1e-9; x += step) {
      const sx = toSx(x);
      ctx.moveTo(sx, 0);
      ctx.lineTo(sx, h);
    }
    const yStart = Math.ceil(yMin / step) * step;
    for (let y = yStart; y <= yMax + 1e-9; y += step) {
      const sy = toSy(y);
      ctx.moveTo(0, sy);
      ctx.lineTo(w, sy);
    }
    ctx.stroke();

    // Primary axes
    ctx.strokeStyle = "rgba(148, 163, 184, 0.36)";
    ctx.lineWidth = 1.25;
    ctx.beginPath();
    if (xMin <= 0 && xMax >= 0) {
      const sx0 = toSx(0);
      ctx.moveTo(sx0, 0);
      ctx.lineTo(sx0, h);
    }
    if (yMin <= 0 && yMax >= 0) {
      const sy0 = toSy(0);
      ctx.moveTo(0, sy0);
      ctx.lineTo(w, sy0);
    }
    ctx.stroke();

    // Tick labels
    ctx.fillStyle = "rgba(148, 163, 184, 0.85)";
    ctx.font = '10.5px ui-monospace, Menlo, Consolas, monospace';
    const axisY = clamp(toSy(0) + 13, 14, h - 6);
    for (let x = xStart; x <= xMax + 1e-9; x += step) {
      if (Math.abs(x) < step * 0.01) continue;
      const sx = toSx(x);
      if (sx > 18 && sx < w - 22) {
        ctx.fillText(Number(x.toFixed(2)).toString(), sx + 3, axisY);
      }
    }
    const axisX = clamp(toSx(0) + 5, 6, w - 34);
    for (let y = yStart; y <= yMax + 1e-9; y += step) {
      if (Math.abs(y) < step * 0.01) continue;
      const sy = toSy(y);
      if (sy > 14 && sy < h - 10) {
        ctx.fillText(Number(y.toFixed(2)).toString(), axisX, sy - 3);
      }
    }
  }

  // -------------------------------------------------------------------------
  // LAB 1: INTERVAL-ARITHMETIC 2D IMPLICIT PLOTTER (JavaScript preview of Ordinate)
  // -------------------------------------------------------------------------

  // Interval arithmetic with outward rounding.
  //
  // For + - * the IEEE-754 result is correctly rounded, so moving an endpoint past its neighbouring
  // double is a rigorous bound.  up/down use the formula of Rump, Zimmermann, Boldo and Melquiond (BIT
  // 49, 2009), which is at least the successor / at most the predecessor for every finite double.
  // ECMAScript does not specify the accuracy of Math.sin; the endpoints are widened by 4 ulp, so the
  // enclosures assume an error of at most 4 ulp there (the fdlibm and glibc routines used by current
  // browsers stay below 1 ulp).
  const ULP_PHI = Math.pow(2, -53) * (1 + Math.pow(2, -52));
  const ULP_ETA = Number.MIN_VALUE;
  const up = (v) => v + (ULP_PHI * Math.abs(v) + ULP_ETA);
  const down = (v) => v - (ULP_PHI * Math.abs(v) + ULP_ETA);
  const PI_LO = Math.PI; // the double below pi
  const PI_HI = 3.1415926535897936; // the double above pi
  const LIBM_REL = Math.pow(2, -50); // 4 ulp <= 2^-50 |v|

  /** May [a0, a1] contain (quarter + 4k) * pi/2 for some integer k?  Never answers no wrongly. */
  function mayContainExtremum(a0, a1, quarter) {
    for (let k = Math.floor((a0 / (0.5 * Math.PI) - quarter) / 4) - 1; ; k++) {
      const m = 0.5 * (quarter + 4 * k); // exact
      const lo = down(Math.min(m * PI_LO, m * PI_HI));
      const hi = up(Math.max(m * PI_LO, m * PI_HI));
      if (lo > a1) return false;
      if (hi >= a0) return true;
    }
  }

  function trigInterval(a, fn, maxQuarter) {
    if (!(Math.abs(a[0]) < 1e8 && Math.abs(a[1]) < 1e8) || a[1] - a[0] >= 6.3) return [-1, 1];
    const s0 = fn(a[0]);
    const s1 = fn(a[1]);
    let lo = Math.min(s0, s1);
    let hi = Math.max(s0, s1);
    lo = Math.max(-1, down(lo - LIBM_REL * Math.abs(lo)));
    hi = Math.min(1, up(hi + LIBM_REL * Math.abs(hi)));
    if (mayContainExtremum(a[0], a[1], maxQuarter)) hi = 1;
    if (mayContainExtremum(a[0], a[1], maxQuarter + 2)) lo = -1;
    return [lo, hi];
  }

  const IA = {
    c: (v) => [v, v],
    add: (a, b) => [down(a[0] + b[0]), up(a[1] + b[1])],
    sub: (a, b) => [down(a[0] - b[1]), up(a[1] - b[0])],
    mul: (a, b) => {
      let lo = Infinity;
      let hi = -Infinity;
      for (const x of a) {
        for (const y of b) {
          const p = x * y;
          const exact = x === 0 || y === 0;
          lo = Math.min(lo, exact ? 0 : down(p));
          hi = Math.max(hi, exact ? 0 : up(p));
        }
      }
      return [lo, hi];
    },
    sq: (a) => {
      const m0 = Math.abs(a[0]);
      const m1 = Math.abs(a[1]);
      const hi = Math.max(m0, m1);
      const lo = a[0] <= 0 && a[1] >= 0 ? 0 : Math.min(m0, m1);
      return [lo === 0 ? 0 : Math.max(0, down(lo * lo)), hi === 0 ? 0 : up(hi * hi)];
    },
    sin: (a) => trigInterval(a, Math.sin, 1),
    cos: (a) => trigInterval(a, Math.cos, 0),
  };

  const INTERVAL_PRESETS = {
    "double-circle": {
      formula: "(x^2 + y^2 - 9)^2 = 0",
      tokens: "<TASK:IMPLICIT_2D> OP:sq OP:- OP:+ OP:sq VAR:x OP:sq VAR:y INT:9",
      evalInterval: (X, Y) => IA.sq(IA.sub(IA.add(IA.sq(X), IA.sq(Y)), IA.c(9))),
      defaultSpan: 4.8,
    },
    "sin-xy": {
      formula: "sin(x * y) = 0",
      tokens: "<TASK:IMPLICIT_2D> OP:sin OP:* VAR:x VAR:y",
      evalInterval: (X, Y) => IA.sin(IA.mul(X, Y)),
      defaultSpan: 5.5,
    },
    "isolated-point": {
      formula: "x^2 + y^2 = 0",
      tokens: "<TASK:IMPLICIT_2D> OP:+ OP:sq VAR:x OP:sq VAR:y",
      evalInterval: (X, Y) => IA.add(IA.sq(X), IA.sq(Y)),
      defaultSpan: 4.0,
    },
    lemniscate: {
      formula: "(x^2 + y^2)^2 - 9*(x^2 - y^2) = 0",
      tokens: "<TASK:IMPLICIT_2D> OP:- OP:sq OP:+ OP:sq VAR:x OP:sq VAR:y OP:* INT:9 OP:- OP:sq VAR:x OP:sq VAR:y",
      evalInterval: (X, Y) => {
        const x2 = IA.sq(X);
        const y2 = IA.sq(Y);
        return IA.sub(IA.sq(IA.add(x2, y2)), IA.mul(IA.c(9), IA.sub(x2, y2)));
      },
      defaultSpan: 4.2,
    },
    "trig-lattice": {
      formula: "sin(2*x) + cos(2*y) - 0.5 = 0",
      tokens: "<TASK:IMPLICIT_2D> OP:- OP:+ OP:sin OP:* INT:2 VAR:x OP:cos OP:* INT:2 VAR:y F:+ MH:50 ML:00 E:-1",
      evalInterval: (X, Y) =>
        IA.sub(IA.add(IA.sin(IA.mul(IA.c(2), X)), IA.cos(IA.mul(IA.c(2), Y))), IA.c(0.5)),
      defaultSpan: 4.8,
    },
  };

  function initIntervalLab() {
    const canvas = document.getElementById("interval-canvas");
    const hudEl = document.getElementById("interval-hud");
    const formulaEl = document.getElementById("interval-formula");
    const tokensEl = document.getElementById("interval-tokens");
    const showProofEl = document.getElementById("interval-show-proof");
    const depthEl = document.getElementById("interval-depth");
    const depthValEl = document.getElementById("interval-depth-val");
    const evalEl = document.getElementById("metric-tiles-eval");
    const prunedEl = document.getElementById("metric-tiles-pruned");
    const rootEl = document.getElementById("metric-tiles-root");
    const msEl = document.getElementById("metric-render-ms");

    const state = {
      presetKey: "double-circle",
      cx: 0,
      cy: 0,
      halfSpanY: INTERVAL_PRESETS["double-circle"].defaultSpan,
      maxDepth: Number(depthEl.value),
      showProof: showProofEl.checked,
      lastTiles: [],
      dragging: false,
      dragStartX: 0,
      dragStartY: 0,
      dragStartCx: 0,
      dragStartCy: 0,
      bounds: { xMin: -5, xMax: 5, yMin: -5, yMax: 5 },
    };

    function getViewportBounds(w, h) {
      const aspect = w / h;
      const hy = state.halfSpanY;
      const hx = hy * aspect;
      return {
        xMin: state.cx - hx,
        xMax: state.cx + hx,
        yMin: state.cy - hy,
        yMax: state.cy + hy,
      };
    }

    function render() {
      const synced = syncCanvasSize(canvas);
      if (!synced) return;
      const { ctx, w, h } = synced;
      const preset = INTERVAL_PRESETS[state.presetKey];
      const b = getViewportBounds(w, h);
      state.bounds = b;

      const t0 = performance.now();
      const prunedPos = [];
      const prunedNeg = [];
      const rootTiles = [];
      let evaluated = 0;

      // Subdivide in square world coordinates covering the viewport
      const maxSpan = Math.max(b.xMax - b.xMin, b.yMax - b.yMin);
      const half = 0.5 * maxSpan;
      const rootX0 = state.cx - half;
      const rootX1 = state.cx + half;
      const rootY0 = state.cy - half;
      const rootY1 = state.cy + half;

      function subdivide(x0, x1, y0, y1, depth) {
        if (x1 < b.xMin || x0 > b.xMax || y1 < b.yMin || y0 > b.yMax) {
          return;
        }
        evaluated += 1;
        const [lo, hi] = preset.evalInterval([x0, x1], [y0, y1]);
        if (lo > 0) {
          prunedPos.push({ x0, x1, y0, y1, lo, hi, kind: "pos" });
          return;
        }
        if (hi < 0) {
          prunedNeg.push({ x0, x1, y0, y1, lo, hi, kind: "neg" });
          return;
        }
        if (depth >= state.maxDepth) {
          rootTiles.push({ x0, x1, y0, y1, lo, hi, kind: "root" });
          return;
        }
        const xm = 0.5 * (x0 + x1);
        const ym = 0.5 * (y0 + y1);
        subdivide(x0, xm, ym, y1, depth + 1);
        subdivide(xm, x1, ym, y1, depth + 1);
        subdivide(x0, xm, y0, ym, depth + 1);
        subdivide(xm, x1, y0, ym, depth + 1);
      }

      subdivide(rootX0, rootX1, rootY0, rootY1, 0);
      const elapsed = performance.now() - t0;
      state.lastTiles = [...rootTiles, ...prunedPos, ...prunedNeg];

      // Paint background
      ctx.fillStyle = "#060911";
      ctx.fillRect(0, 0, w, h);

      const toSx = (x) => ((x - b.xMin) / (b.xMax - b.xMin)) * w;
      const toSy = (y) => ((b.yMax - y) / (b.yMax - b.yMin)) * h;

      if (state.showProof) {
        // Draw tiles excluded with F > 0
        ctx.fillStyle = "rgba(59, 130, 246, 0.11)";
        ctx.strokeStyle = "rgba(96, 165, 250, 0.24)";
        ctx.lineWidth = 0.75;
        for (let i = 0; i < prunedPos.length; i++) {
          const t = prunedPos[i];
          const sx = toSx(t.x0);
          const sy = toSy(t.y1);
          const sw = toSx(t.x1) - sx;
          const sh = toSy(t.y0) - sy;
          ctx.fillRect(sx, sy, sw, sh);
          if (sw > 4 && sh > 4) ctx.strokeRect(sx, sy, sw, sh);
        }

        // Draw tiles excluded with F < 0
        ctx.fillStyle = "rgba(244, 63, 94, 0.12)";
        ctx.strokeStyle = "rgba(251, 113, 133, 0.26)";
        for (let i = 0; i < prunedNeg.length; i++) {
          const t = prunedNeg[i];
          const sx = toSx(t.x0);
          const sy = toSy(t.y1);
          const sw = toSx(t.x1) - sx;
          const sh = toSy(t.y0) - sy;
          ctx.fillRect(sx, sy, sw, sh);
          if (sw > 4 && sh > 4) ctx.strokeRect(sx, sy, sw, sh);
        }
      }

      drawCartesianGrid(ctx, w, h, b.xMin, b.xMax, b.yMin, b.yMax);

      // Draw undecided tiles (0 in F(B)): they may contain a root
      ctx.fillStyle = state.showProof ? "rgba(56, 189, 248, 0.92)" : "#38bdf8";
      for (let i = 0; i < rootTiles.length; i++) {
        const t = rootTiles[i];
        const sx = toSx(t.x0);
        const sy = toSy(t.y1);
        const sw = Math.max(2.2, toSx(t.x1) - sx);
        const sh = Math.max(2.2, toSy(t.y0) - sy);
        ctx.fillRect(sx, sy, sw, sh);
      }

      // Highlight isolated point clearly with subtle concentric target ring when active
      if (state.presetKey === "isolated-point") {
        const ox = toSx(0);
        const oy = toSy(0);
        ctx.strokeStyle = "rgba(245, 158, 11, 0.85)";
        ctx.lineWidth = 1.5;
        ctx.beginPath();
        ctx.arc(ox, oy, 11, 0, Math.PI * 2);
        ctx.stroke();
      }

      // Update UI readouts
      formulaEl.textContent = preset.formula;
      tokensEl.textContent = preset.tokens;
      evalEl.textContent = evaluated.toLocaleString();
      prunedEl.textContent = (prunedPos.length + prunedNeg.length).toLocaleString();
      rootEl.textContent = rootTiles.length.toLocaleString();
      msEl.textContent = `${elapsed.toFixed(1)} ms`;
    }

    // Preset selection
    document.querySelectorAll("#panel-interval .preset-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const key = btn.dataset.preset;
        if (!INTERVAL_PRESETS[key]) return;
        document
          .querySelectorAll("#panel-interval .preset-btn")
          .forEach((b) => b.classList.toggle("active", b === btn));
        state.presetKey = key;
        state.cx = 0;
        state.cy = 0;
        state.halfSpanY = INTERVAL_PRESETS[key].defaultSpan;
        render();
      });
    });

    showProofEl.addEventListener("change", () => {
      state.showProof = showProofEl.checked;
      render();
    });

    depthEl.addEventListener("input", () => {
      state.maxDepth = Number(depthEl.value);
      const res = 1 << state.maxDepth;
      depthValEl.textContent = `${state.maxDepth} (${res}×${res})`;
      render();
    });

    document.getElementById("interval-zoom-in").addEventListener("click", () => {
      state.halfSpanY = Math.max(0.25, state.halfSpanY * 0.72);
      render();
    });

    document.getElementById("interval-zoom-out").addEventListener("click", () => {
      state.halfSpanY = Math.min(25, state.halfSpanY * 1.38);
      render();
    });

    document.getElementById("interval-reset-view").addEventListener("click", () => {
      state.cx = 0;
      state.cy = 0;
      state.halfSpanY = INTERVAL_PRESETS[state.presetKey].defaultSpan;
      render();
    });

    // Pointer pan + live interval bound inspection
    canvas.addEventListener("pointerdown", (e) => {
      state.dragging = true;
      state.dragStartX = e.clientX;
      state.dragStartY = e.clientY;
      state.dragStartCx = state.cx;
      state.dragStartCy = state.cy;
      canvas.setPointerCapture(e.pointerId);
    });

    canvas.addEventListener("pointermove", (e) => {
      const rect = canvas.getBoundingClientRect();
      const px = e.clientX - rect.left;
      const py = e.clientY - rect.top;
      if (state.dragging) {
        const dxPx = e.clientX - state.dragStartX;
        const dyPx = e.clientY - state.dragStartY;
        const b = state.bounds;
        state.cx = state.dragStartCx - (dxPx / rect.width) * (b.xMax - b.xMin);
        state.cy = state.dragStartCy + (dyPx / rect.height) * (b.yMax - b.yMin);
        render();
        return;
      }

      const b = state.bounds;
      const wx = b.xMin + (px / rect.width) * (b.xMax - b.xMin);
      const wy = b.yMax - (py / rect.height) * (b.yMax - b.yMin);
      let hit = null;
      for (let i = 0; i < state.lastTiles.length; i++) {
        const t = state.lastTiles[i];
        if (wx >= t.x0 && wx <= t.x1 && wy >= t.y0 && wy <= t.y1) {
          hit = t;
          break;
        }
      }
      if (hit) {
        const tag =
          hit.kind === "root"
            ? "UNDECIDED, 0 ∈ F(B)"
            : hit.kind === "pos"
            ? "EXCLUDED, F > 0"
            : "EXCLUDED, F < 0";
        hudEl.innerHTML = `(${wx.toFixed(2)}, ${wy.toFixed(2)}) &middot; <strong>${tag}</strong> &middot; F(B) = [${hit.lo.toFixed(3)}, ${hit.hi.toFixed(3)}]`;
      }
    });

    const endDrag = () => {
      state.dragging = false;
    };
    canvas.addEventListener("pointerup", endDrag);
    canvas.addEventListener("pointercancel", endDrag);

    canvas.addEventListener(
      "wheel",
      (e) => {
        e.preventDefault();
        const factor = e.deltaY > 0 ? 1.15 : 0.87;
        state.halfSpanY = clamp(state.halfSpanY * factor, 0.2, 30);
        render();
      },
      { passive: false }
    );

    // The same with the keyboard when the plot has the focus.
    canvas.addEventListener("keydown", (e) => {
      if (e.ctrlKey || e.metaKey || e.altKey) return;
      const step = 0.2 * state.halfSpanY;
      if (e.key === "ArrowLeft") state.cx -= step;
      else if (e.key === "ArrowRight") state.cx += step;
      else if (e.key === "ArrowUp") state.cy += step;
      else if (e.key === "ArrowDown") state.cy -= step;
      else if (e.key === "+" || e.key === "=") state.halfSpanY = clamp(state.halfSpanY * 0.87, 0.2, 30);
      else if (e.key === "-") state.halfSpanY = clamp(state.halfSpanY * 1.15, 0.2, 30);
      else return;
      e.preventDefault();
      render();
    });

    return { render };
  }

  // -------------------------------------------------------------------------
  // LAB 2: LIVE BIDIRECTIONAL GRAB-AND-BEND CURVE MANIPULATION
  // -------------------------------------------------------------------------

  function solveLinear3x3(A, b) {
    // Gaussian elimination with partial pivoting for 3x3 normal equations
    const M = [
      [A[0][0], A[0][1], A[0][2], b[0]],
      [A[1][0], A[1][1], A[1][2], b[1]],
      [A[2][0], A[2][1], A[2][2], b[2]],
    ];
    for (let col = 0; col < 3; col++) {
      let pivotRow = col;
      let maxAbs = Math.abs(M[col][col]);
      for (let r = col + 1; r < 3; r++) {
        if (Math.abs(M[r][col]) > maxAbs) {
          maxAbs = Math.abs(M[r][col]);
          pivotRow = r;
        }
      }
      if (maxAbs < 1e-12) return null;
      if (pivotRow !== col) {
        const tmp = M[col];
        M[col] = M[pivotRow];
        M[pivotRow] = tmp;
      }
      const piv = M[col][col];
      for (let r = col + 1; r < 3; r++) {
        const f = M[r][col] / piv;
        for (let c = col; c < 4; c++) {
          M[r][c] -= f * M[col][c];
        }
      }
    }
    const x = [0, 0, 0];
    for (let r = 2; r >= 0; r--) {
      let sum = M[r][3];
      for (let c = r + 1; c < 3; c++) {
        sum -= M[r][c] * x[c];
      }
      x[r] = sum / M[r][r];
    }
    return x;
  }

  const GRAB_FAMILIES = {
    sinusoid: {
      labels: ["Amplitude (a)", "Frequency (b)", "Vertical Offset (c)"],
      bounds: [
        [-4.0, 4.0],
        [0.25, 3.5],
        [-3.5, 3.5],
      ],
      defaults: [2.0, 1.0, 0.0],
      defaultHandleXs: [-1.8, 0.0, 1.8],
      evalY: (x, p) => p[0] * Math.sin(p[1] * x) + p[2],
      jacobian: (x, p) => [
        Math.sin(p[1] * x),
        p[0] * x * Math.cos(p[1] * x),
        1.0,
      ],
      formatFormula: (p) =>
        `y = ${p[0].toFixed(2)} · sin(${p[1].toFixed(2)} · x) ${p[2] >= 0 ? "+" : "−"} ${Math.abs(p[2]).toFixed(2)}`,
      formatTokens: (p) =>
        `<TASK:DATA_REG> OP:+ OP:* ${toImplicateNumTokens(p[0])} OP:sin OP:* ${toImplicateNumTokens(p[1])} VAR:x ${toImplicateNumTokens(p[2])}`,
    },
    parabola: {
      labels: ["Curvature (a)", "Vertex X (h)", "Vertex Y (k)"],
      bounds: [
        [-2.5, 2.5],
        [-3.5, 3.5],
        [-3.5, 3.5],
      ],
      defaults: [0.45, 0.0, -1.5],
      defaultHandleXs: [-2.0, 0.0, 2.0],
      evalY: (x, p) => p[0] * (x - p[1]) * (x - p[1]) + p[2],
      jacobian: (x, p) => [
        (x - p[1]) * (x - p[1]),
        -2.0 * p[0] * (x - p[1]),
        1.0,
      ],
      formatFormula: (p) =>
        `y = ${p[0].toFixed(2)} · (x ${p[1] >= 0 ? "−" : "+"} ${Math.abs(p[1]).toFixed(2)})² ${p[2] >= 0 ? "+" : "−"} ${Math.abs(p[2]).toFixed(2)}`,
      formatTokens: (p) =>
        `<TASK:DATA_REG> OP:+ OP:* ${toImplicateNumTokens(p[0])} OP:sq OP:- VAR:x ${toImplicateNumTokens(p[1])} ${toImplicateNumTokens(p[2])}`,
    },
  };

  function initGrabLab() {
    const canvas = document.getElementById("grab-canvas");
    const hudEl = document.getElementById("grab-hud");
    const formulaEl = document.getElementById("grab-formula");
    const tokensEl = document.getElementById("grab-tokens");
    const rmsEl = document.getElementById("metric-grab-rms");
    const itersEl = document.getElementById("metric-grab-iters");
    const pinOthersEl = document.getElementById("grab-pin-others");

    const sliders = [
      document.getElementById("grab-p1"),
      document.getElementById("grab-p2"),
      document.getElementById("grab-p3"),
    ];
    const sliderLabels = [
      document.getElementById("grab-p1-label"),
      document.getElementById("grab-p2-label"),
      document.getElementById("grab-p3-label"),
    ];
    const sliderVals = [
      document.getElementById("grab-p1-val"),
      document.getElementById("grab-p2-val"),
      document.getElementById("grab-p3-val"),
    ];

    // The current curve as prefix tokens with full-precision constants, for the server.
    const exactTokens = () => {
      const [a, b, c] = state.params.map((v) => `NUM:${v}`);
      return state.familyKey === "sinusoid"
        ? ["OP:+", "OP:*", a, "OP:sin", "OP:*", b, "VAR:x", c]
        : ["OP:+", "OP:*", a, "OP:sq", "OP:-", "VAR:x", b, c];
    };
    const serverCheck = initGrabServerCheck(() => ({
      tokens: exactTokens(),
      evalY: (x) => GRAB_FAMILIES[state.familyKey].evalY(x, state.params),
    }));

    const state = {
      familyKey: "sinusoid",
      params: [...GRAB_FAMILIES.sinusoid.defaults],
      handles: [],
      activeHandle: -1,
      hoverHandle: -1,
      lastRms: 0,
      lastIters: 0,
      bounds: { xMin: -5, xMax: 5, yMin: -4.2, yMax: 4.2 },
    };

    function resetHandlesToCurve() {
      const fam = GRAB_FAMILIES[state.familyKey];
      const xs =
        state.familyKey === "parabola"
          ? [state.params[1] - 2.0, state.params[1], state.params[1] + 2.0]
          : fam.defaultHandleXs;
      state.handles = xs.map((x) => ({
        x,
        y: fam.evalY(x, state.params),
      }));
    }

    function syncSlidersFromParams() {
      const fam = GRAB_FAMILIES[state.familyKey];
      for (let i = 0; i < 3; i++) {
        sliderLabels[i].textContent = fam.labels[i];
        sliders[i].min = String(fam.bounds[i][0]);
        sliders[i].max = String(fam.bounds[i][1]);
        sliders[i].value = String(state.params[i]);
        sliderVals[i].textContent = state.params[i].toFixed(2);
      }
      formulaEl.textContent = fam.formatFormula(state.params);
      tokensEl.textContent = fam.formatTokens(state.params);
      rmsEl.textContent = state.lastRms.toFixed(4);
      itersEl.textContent = String(state.lastIters);
      serverCheck.schedule();
    }

    function solveLevenbergMarquardt(targets, weights) {
      const fam = GRAB_FAMILIES[state.familyKey];
      let p = [...state.params];
      const pInit = [...state.params];
      let lambda = 0.05;
      const priorReg = pinOthersEl.checked ? 0.002 : 0.03;

      const evalCost = (cand) => {
        let s = 0;
        for (let i = 0; i < targets.length; i++) {
          const r = fam.evalY(targets[i].x, cand) - targets[i].y;
          s += weights[i] * r * r;
        }
        for (let j = 0; j < 3; j++) {
          const dp = cand[j] - pInit[j];
          s += priorReg * dp * dp;
        }
        return s;
      };

      let cost = evalCost(p);
      let iters = 0;
      for (let iter = 0; iter < 24; iter++) {
        iters = iter + 1;
        const JTJ = [
          [0, 0, 0],
          [0, 0, 0],
          [0, 0, 0],
        ];
        const JTr = [0, 0, 0];

        for (let i = 0; i < targets.length; i++) {
          const w = weights[i];
          const r = targets[i].y - fam.evalY(targets[i].x, p);
          const J = fam.jacobian(targets[i].x, p);
          for (let a = 0; a < 3; a++) {
            JTr[a] += w * J[a] * r;
            for (let b = 0; b < 3; b++) {
              JTJ[a][b] += w * J[a] * J[b];
            }
          }
        }

        for (let j = 0; j < 3; j++) {
          JTJ[j][j] += lambda + priorReg;
          JTr[j] -= priorReg * (p[j] - pInit[j]);
        }

        const delta = solveLinear3x3(JTJ, JTr);
        if (!delta) break;

        const cand = [
          clamp(p[0] + delta[0], fam.bounds[0][0], fam.bounds[0][1]),
          clamp(p[1] + delta[1], fam.bounds[1][0], fam.bounds[1][1]),
          clamp(p[2] + delta[2], fam.bounds[2][0], fam.bounds[2][1]),
        ];
        const candCost = evalCost(cand);
        if (candCost < cost) {
          const improv = cost - candCost;
          p = cand;
          cost = candCost;
          lambda = Math.max(1e-5, lambda * 0.45);
          if (improv < 1e-8) break;
        } else {
          lambda = Math.min(1e4, lambda * 4.0);
        }
      }

      let sqErr = 0;
      for (let i = 0; i < targets.length; i++) {
        const diff = fam.evalY(targets[i].x, p) - targets[i].y;
        sqErr += diff * diff;
      }
      state.params = p;
      state.lastRms = Math.sqrt(sqErr / targets.length);
      state.lastIters = iters;
    }

    function render() {
      const synced = syncCanvasSize(canvas);
      if (!synced) return;
      const { ctx, w, h } = synced;
      const fam = GRAB_FAMILIES[state.familyKey];

      const halfY = 4.2;
      const halfX = halfY * (w / h);
      const b = { xMin: -halfX, xMax: halfX, yMin: -halfY, yMax: halfY };
      state.bounds = b;

      const toSx = (x) => ((x - b.xMin) / (b.xMax - b.xMin)) * w;
      const toSy = (y) => ((b.yMax - y) / (b.yMax - b.yMin)) * h;

      ctx.fillStyle = "#060911";
      ctx.fillRect(0, 0, w, h);
      drawCartesianGrid(ctx, w, h, b.xMin, b.xMax, b.yMin, b.yMax);

      // Draw solved curve with subtle glow
      ctx.save();
      ctx.strokeStyle = "rgba(56, 189, 248, 0.25)";
      ctx.lineWidth = 7;
      ctx.beginPath();
      const samples = 280;
      for (let i = 0; i <= samples; i++) {
        const x = b.xMin + ((b.xMax - b.xMin) * i) / samples;
        const y = fam.evalY(x, state.params);
        const sx = toSx(x);
        const sy = toSy(y);
        if (i === 0) ctx.moveTo(sx, sy);
        else ctx.lineTo(sx, sy);
      }
      ctx.stroke();

      ctx.strokeStyle = "#38bdf8";
      ctx.lineWidth = 2.5;
      ctx.stroke();
      ctx.restore();

      // Draw draggable handles and spring tether if residual > 0
      for (let i = 0; i < state.handles.length; i++) {
        const hnd = state.handles[i];
        const curveY = fam.evalY(hnd.x, state.params);
        const hx = toSx(hnd.x);
        const hy = toSy(hnd.y);
        const cy = toSy(curveY);

        if (Math.abs(hy - cy) > 2) {
          ctx.strokeStyle = "rgba(245, 158, 11, 0.55)";
          ctx.setLineDash([4, 4]);
          ctx.lineWidth = 1.5;
          ctx.beginPath();
          ctx.moveTo(hx, cy);
          ctx.lineTo(hx, hy);
          ctx.stroke();
          ctx.setLineDash([]);
        }

        const isActive = i === state.activeHandle;
        const isHover = i === state.hoverHandle;
        const radius = isActive ? 10 : isHover ? 9 : 7.5;

        ctx.beginPath();
        ctx.arc(hx, hy, radius + 6, 0, Math.PI * 2);
        ctx.fillStyle = isActive
          ? "rgba(245, 158, 11, 0.28)"
          : "rgba(245, 158, 11, 0.12)";
        ctx.fill();

        ctx.beginPath();
        ctx.arc(hx, hy, radius, 0, Math.PI * 2);
        ctx.fillStyle = isActive ? "#fbbf24" : "#f59e0b";
        ctx.fill();
        ctx.lineWidth = 2;
        ctx.strokeStyle = "#070b14";
        ctx.stroke();

        ctx.fillStyle = "#e2e8f0";
        ctx.font = '11px ui-monospace, Menlo, Consolas, monospace';
        ctx.fillText(`H${i + 1} (${hnd.x.toFixed(1)}, ${hnd.y.toFixed(1)})`, hx + 13, hy - 10);
      }

      syncSlidersFromParams();
    }

    function clientToWorld(e) {
      const rect = canvas.getBoundingClientRect();
      const px = e.clientX - rect.left;
      const py = e.clientY - rect.top;
      const b = state.bounds;
      return {
        px,
        py,
        wx: b.xMin + (px / rect.width) * (b.xMax - b.xMin),
        wy: b.yMax - (py / rect.height) * (b.yMax - b.yMin),
        w: rect.width,
        h: rect.height,
      };
    }

    canvas.addEventListener("pointerdown", (e) => {
      const { px, py, w, h } = clientToWorld(e);
      const b = state.bounds;
      const toSx = (x) => ((x - b.xMin) / (b.xMax - b.xMin)) * w;
      const toSy = (y) => ((b.yMax - y) / (b.yMax - b.yMin)) * h;

      let best = -1;
      let bestDist = 22;
      for (let i = 0; i < state.handles.length; i++) {
        const d = Math.hypot(toSx(state.handles[i].x) - px, toSy(state.handles[i].y) - py);
        if (d < bestDist) {
          bestDist = d;
          best = i;
        }
      }
      if (best !== -1) {
        state.activeHandle = best;
        canvas.setPointerCapture(e.pointerId);
        canvas.style.cursor = "grabbing";
        render();
      }
    });

    canvas.addEventListener("pointermove", (e) => {
      const { px, py, wx, wy, w, h } = clientToWorld(e);
      const b = state.bounds;
      const toSx = (x) => ((x - b.xMin) / (b.xMax - b.xMin)) * w;
      const toSy = (y) => ((b.yMax - y) / (b.yMax - b.yMin)) * h;

      if (state.activeHandle !== -1) {
        const idx = state.activeHandle;
        const clampedX = clamp(wx, b.xMin + 0.3, b.xMax - 0.3);
        const clampedY = clamp(wy, b.yMin + 0.2, b.yMax - 0.2);
        // Keep middle sinusoid handle near x=0 if user wants pure vertical offset, otherwise free drag
        state.handles[idx] = { x: clampedX, y: clampedY };

        const weights = state.handles.map((_, i) =>
          i === idx ? 1.0 : pinOthersEl.checked ? 0.85 : 0.2
        );
        solveLevenbergMarquardt(state.handles, weights);
        hudEl.innerHTML = `Dragging <strong>H${idx + 1}</strong> &rarr; (${clampedX.toFixed(2)}, ${clampedY.toFixed(2)}) &middot; Solved in <strong>${state.lastIters}</strong> LM iters (RMS ${state.lastRms.toFixed(4)})`;
        render();
        return;
      }

      let hover = -1;
      for (let i = 0; i < state.handles.length; i++) {
        const d = Math.hypot(toSx(state.handles[i].x) - px, toSy(state.handles[i].y) - py);
        if (d < 20) {
          hover = i;
          break;
        }
      }
      if (hover !== state.hoverHandle) {
        state.hoverHandle = hover;
        canvas.style.cursor = hover !== -1 ? "grab" : "crosshair";
        render();
      }
    });

    const releaseHandle = () => {
      if (state.activeHandle !== -1) {
        const fam = GRAB_FAMILIES[state.familyKey];
        for (let i = 0; i < state.handles.length; i++) {
          state.handles[i].y = fam.evalY(state.handles[i].x, state.params);
        }
        state.activeHandle = -1;
        canvas.style.cursor = "crosshair";
        render();
      }
    };
    canvas.addEventListener("pointerup", releaseHandle);
    canvas.addEventListener("pointercancel", releaseHandle);

    // Bidirectional slider -> curve coupling
    sliders.forEach((sl, idx) => {
      sl.addEventListener("input", () => {
        state.params[idx] = Number(sl.value);
        state.lastRms = 0;
        state.lastIters = 0;
        const fam = GRAB_FAMILIES[state.familyKey];
        if (state.familyKey === "parabola" && idx === 1) {
          resetHandlesToCurve();
        } else {
          for (let i = 0; i < state.handles.length; i++) {
            state.handles[i].y = fam.evalY(state.handles[i].x, state.params);
          }
        }
        render();
      });
    });

    // Family switcher
    document.querySelectorAll("#panel-grab .preset-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const famKey = btn.dataset.family;
        if (!GRAB_FAMILIES[famKey]) return;
        document
          .querySelectorAll("#panel-grab .preset-btn")
          .forEach((b) => b.classList.toggle("active", b === btn));
        state.familyKey = famKey;
        state.params = [...GRAB_FAMILIES[famKey].defaults];
        state.lastRms = 0;
        state.lastIters = 0;
        resetHandlesToCurve();
        render();
      });
    });

    document.getElementById("grab-reset").addEventListener("click", () => {
      state.params = [...GRAB_FAMILIES[state.familyKey].defaults];
      state.lastRms = 0;
      state.lastIters = 0;
      resetHandlesToCurve();
      render();
    });

    document.getElementById("grab-randomize").addEventListener("click", () => {
      const fam = GRAB_FAMILIES[state.familyKey];
      state.params = fam.bounds.map(([lo, hi]) => {
        const margin = (hi - lo) * 0.2;
        return Number((lo + margin + Math.random() * (hi - lo - 2 * margin)).toFixed(2));
      });
      state.lastRms = 0;
      state.lastIters = 0;
      resetHandlesToCurve();
      render();
    });

    resetHandlesToCurve();
    return { render };
  }

  // -------------------------------------------------------------------------
  // LAB 3: NONLINEAR PENDULUM SYMPLECTIC PHASE-SPACE & ENERGY SIMULATOR
  // -------------------------------------------------------------------------

  function initPendulumLab() {
    const rigCanvas = document.getElementById("pendulum-rig-canvas");
    const phaseCanvas = document.getElementById("pendulum-phase-canvas");
    const energyCanvas = document.getElementById("pendulum-energy-canvas");

    const playBtn = document.getElementById("pend-play-pause");
    const stepBtn = document.getElementById("pend-step");
    const resetBtn = document.getElementById("pend-reset");

    const theta0El = document.getElementById("pend-theta0");
    const theta0ValEl = document.getElementById("pend-theta0-val");
    const p0El = document.getElementById("pend-p0");
    const p0ValEl = document.getElementById("pend-p0-val");
    const dtEl = document.getElementById("pend-dt");
    const dtValEl = document.getElementById("pend-dt-val");
    const gEl = document.getElementById("pend-g");
    const gValEl = document.getElementById("pend-g-val");
    const showEulerEl = document.getElementById("pend-show-euler");

    const timeEl = document.getElementById("metric-pend-time");
    const e0El = document.getElementById("metric-pend-e0");
    const verletDriftEl = document.getElementById("metric-pend-verlet-drift");
    const eulerDriftEl = document.getElementById("metric-pend-euler-drift");

    const hamiltonian = (theta, p, g) => 0.5 * p * p + g * (1.0 - Math.cos(theta));

    const wrapAngle = (a) => {
      let r = ((a + Math.PI) % (2 * Math.PI));
      if (r < 0) r += 2 * Math.PI;
      return r - Math.PI;
    };

    const state = {
      running: !window.matchMedia("(prefers-reduced-motion: reduce)").matches,
      theta0: Number(theta0El.value),
      p0: Number(p0El.value),
      dt: Number(dtEl.value),
      g: Number(gEl.value),
      showEuler: showEulerEl.checked,
      t: 0,
      e0: 0,
      verlet: { theta: 0, p: 0, trail: [] },
      euler: { theta: 0, p: 0, trail: [] },
      energyHistory: [],
    };

    function resetSim() {
      state.t = 0;
      state.e0 = hamiltonian(state.theta0, state.p0, state.g);
      state.verlet = {
        theta: state.theta0,
        p: state.p0,
        trail: [{ theta: wrapAngle(state.theta0), p: state.p0 }],
      };
      state.euler = {
        theta: state.theta0,
        p: state.p0,
        trail: [{ theta: wrapAngle(state.theta0), p: state.p0 }],
      };
      state.energyHistory = [{ t: 0, dVerlet: 0, dEuler: 0 }];
      render();
    }

    function stepPhysics() {
      const { dt, g } = state;

      // 1. Symplectic Störmer-Verlet (Leapfrog)
      const pHalf = state.verlet.p - 0.5 * dt * g * Math.sin(state.verlet.theta);
      const thNext = state.verlet.theta + dt * pHalf;
      const pNext = pHalf - 0.5 * dt * g * Math.sin(thNext);
      state.verlet.theta = thNext;
      state.verlet.p = pNext;
      state.verlet.trail.push({ theta: wrapAngle(thNext), p: pNext });
      if (state.verlet.trail.length > 480) state.verlet.trail.shift();

      // 2. Non-Symplectic Explicit Euler (for direct contrast)
      const eThNext = state.euler.theta + dt * state.euler.p;
      const ePNext = state.euler.p - dt * g * Math.sin(state.euler.theta);
      // Cap runaway Euler momentum so canvas stays legible
      state.euler.theta = eThNext;
      state.euler.p = clamp(ePNext, -25, 25);
      state.euler.trail.push({ theta: wrapAngle(eThNext), p: state.euler.p });
      if (state.euler.trail.length > 480) state.euler.trail.shift();

      state.t += dt;
      const dVerlet = hamiltonian(state.verlet.theta, state.verlet.p, g) - state.e0;
      const dEuler = hamiltonian(state.euler.theta, state.euler.p, g) - state.e0;
      state.energyHistory.push({ t: state.t, dVerlet, dEuler });
      if (state.energyHistory.length > 360) state.energyHistory.shift();
    }

    function renderRig() {
      const synced = syncCanvasSize(rigCanvas);
      if (!synced) return;
      const { ctx, w, h } = synced;

      ctx.fillStyle = "#060911";
      ctx.fillRect(0, 0, w, h);

      const cx = w * 0.5;
      const cy = h * 0.44;
      const rodLen = Math.min(w, h) * 0.36;

      // Reference circle & vertical plumb line
      ctx.strokeStyle = "rgba(148, 163, 184, 0.14)";
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.arc(cx, cy, rodLen, 0, Math.PI * 2);
      ctx.stroke();

      ctx.setLineDash([4, 4]);
      ctx.beginPath();
      ctx.moveTo(cx, cy);
      ctx.lineTo(cx, cy + rodLen + 12);
      ctx.stroke();
      ctx.setLineDash([]);

      // Ghost Explicit Euler pendulum
      if (state.showEuler) {
        const ex = cx + rodLen * Math.sin(state.euler.theta);
        const ey = cy + rodLen * Math.cos(state.euler.theta);
        ctx.strokeStyle = "rgba(251, 113, 133, 0.45)";
        ctx.lineWidth = 2;
        ctx.beginPath();
        ctx.moveTo(cx, cy);
        ctx.lineTo(ex, ey);
        ctx.stroke();

        ctx.beginPath();
        ctx.arc(ex, ey, 9, 0, Math.PI * 2);
        ctx.fillStyle = "rgba(251, 113, 133, 0.55)";
        ctx.fill();
      }

      // Symplectic Verlet pendulum
      const bx = cx + rodLen * Math.sin(state.verlet.theta);
      const by = cy + rodLen * Math.cos(state.verlet.theta);

      ctx.strokeStyle = "#e2e8f0";
      ctx.lineWidth = 2.6;
      ctx.beginPath();
      ctx.moveTo(cx, cy);
      ctx.lineTo(bx, by);
      ctx.stroke();

      // Tangential velocity vector
      const vScale = 9;
      const vx = state.verlet.p * Math.cos(state.verlet.theta) * vScale;
      const vy = -state.verlet.p * Math.sin(state.verlet.theta) * vScale;
      ctx.strokeStyle = "#34d399";
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.moveTo(bx, by);
      ctx.lineTo(bx + vx, by + vy);
      ctx.stroke();

      // Glowing bob
      ctx.beginPath();
      ctx.arc(bx, by, 18, 0, Math.PI * 2);
      ctx.fillStyle = "rgba(56, 189, 248, 0.2)";
      ctx.fill();

      ctx.beginPath();
      ctx.arc(bx, by, 11, 0, Math.PI * 2);
      ctx.fillStyle = "#38bdf8";
      ctx.fill();
      ctx.lineWidth = 2;
      ctx.strokeStyle = "#070b14";
      ctx.stroke();

      // Pivot
      ctx.beginPath();
      ctx.arc(cx, cy, 4.5, 0, Math.PI * 2);
      ctx.fillStyle = "#94a3b8";
      ctx.fill();
    }

    function renderPhase() {
      const synced = syncCanvasSize(phaseCanvas);
      if (!synced) return;
      const { ctx, w, h } = synced;

      const xMin = -Math.PI;
      const xMax = Math.PI;
      const pBound = Math.max(7.5, Math.sqrt(4.5 * state.g) + 1.5);
      const yMin = -pBound;
      const yMax = pBound;

      const toSx = (th) => ((th - xMin) / (xMax - xMin)) * w;
      const toSy = (p) => ((yMax - p) / (yMax - yMin)) * h;

      ctx.fillStyle = "#060911";
      ctx.fillRect(0, 0, w, h);
      drawCartesianGrid(ctx, w, h, xMin, xMax, yMin, yMax);

      // Draw exact Hamiltonian iso-energy contours + separatrix (E = 2g)
      const sepE = 2 * state.g;
      const levels = [0.25 * sepE, 0.55 * sepE, 0.85 * sepE, sepE, 1.35 * sepE, 1.8 * sepE];
      levels.forEach((E) => {
        const isSep = Math.abs(E - sepE) < 1e-6;
        ctx.strokeStyle = isSep ? "rgba(245, 158, 11, 0.35)" : "rgba(148, 163, 184, 0.14)";
        ctx.lineWidth = isSep ? 1.4 : 1;
        for (const sign of [1, -1]) {
          ctx.beginPath();
          let started = false;
          for (let i = 0; i <= 140; i++) {
            const th = xMin + ((xMax - xMin) * i) / 140;
            const inside = 2 * (E - state.g * (1 - Math.cos(th)));
            if (inside >= 0) {
              const sx = toSx(th);
              const sy = toSy(sign * Math.sqrt(inside));
              if (!started) {
                ctx.moveTo(sx, sy);
                started = true;
              } else {
                ctx.lineTo(sx, sy);
              }
            } else {
              started = false;
            }
          }
          ctx.stroke();
        }
      });

      const drawTrail = (trail, color, dotColor) => {
        if (trail.length < 2) return;
        ctx.strokeStyle = color;
        ctx.lineWidth = 2;
        ctx.beginPath();
        for (let i = 0; i < trail.length; i++) {
          const cur = trail[i];
          const sx = toSx(cur.theta);
          const sy = toSy(cur.p);
          if (i === 0 || Math.abs(cur.theta - trail[i - 1].theta) > Math.PI) {
            ctx.moveTo(sx, sy);
          } else {
            ctx.lineTo(sx, sy);
          }
        }
        ctx.stroke();

        const head = trail[trail.length - 1];
        ctx.beginPath();
        ctx.arc(toSx(head.theta), toSy(head.p), 5, 0, Math.PI * 2);
        ctx.fillStyle = dotColor;
        ctx.fill();
      };

      if (state.showEuler) {
        drawTrail(state.euler.trail, "rgba(251, 113, 133, 0.65)", "#fb7185");
      }
      drawTrail(state.verlet.trail, "#38bdf8", "#7dd3fc");
    }

    function renderEnergy() {
      const synced = syncCanvasSize(energyCanvas);
      if (!synced) return;
      const { ctx, w, h } = synced;

      ctx.fillStyle = "#060911";
      ctx.fillRect(0, 0, w, h);

      const padL = 52;
      const padR = 16;
      const padT = 26;
      const padB = 20;
      const plotW = Math.max(10, w - padL - padR);
      const plotH = Math.max(10, h - padT - padB);

      let maxAbs = 0.05;
      for (let i = 0; i < state.energyHistory.length; i++) {
        const pt = state.energyHistory[i];
        maxAbs = Math.max(maxAbs, Math.abs(pt.dVerlet));
        if (state.showEuler) {
          maxAbs = Math.max(maxAbs, Math.min(25, Math.abs(pt.dEuler)));
        }
      }
      maxAbs *= 1.15;

      const toX = (idx) =>
        padL + (idx / Math.max(1, state.energyHistory.length - 1)) * plotW;
      const toY = (val) =>
        padT + (0.5 - clamp(val, -maxAbs, maxAbs) / (2 * maxAbs)) * plotH;

      // Zero energy drift baseline
      const y0 = toY(0);
      ctx.strokeStyle = "rgba(148, 163, 184, 0.25)";
      ctx.lineWidth = 1;
      ctx.setLineDash([4, 4]);
      ctx.beginPath();
      ctx.moveTo(padL, y0);
      ctx.lineTo(padL + plotW, y0);
      ctx.stroke();
      ctx.setLineDash([]);

      // Y scale labels
      ctx.fillStyle = "rgba(148, 163, 184, 0.65)";
      ctx.font = '10px ui-monospace, Menlo, Consolas, monospace';
      ctx.fillText(`+${maxAbs.toFixed(2)}`, 6, padT + 6);
      ctx.fillText("0.00", 14, y0 + 3);
      ctx.fillText(`-${maxAbs.toFixed(2)}`, 6, padT + plotH);

      if (state.energyHistory.length >= 2) {
        if (state.showEuler) {
          ctx.strokeStyle = "rgba(251, 113, 133, 0.85)";
          ctx.lineWidth = 1.8;
          ctx.beginPath();
          state.energyHistory.forEach((pt, idx) => {
            const x = toX(idx);
            const y = toY(pt.dEuler);
            if (idx === 0) ctx.moveTo(x, y);
            else ctx.lineTo(x, y);
          });
          ctx.stroke();
        }

        ctx.strokeStyle = "#38bdf8";
        ctx.lineWidth = 2.2;
        ctx.beginPath();
        state.energyHistory.forEach((pt, idx) => {
          const x = toX(idx);
          const y = toY(pt.dVerlet);
          if (idx === 0) ctx.moveTo(x, y);
          else ctx.lineTo(x, y);
        });
        ctx.stroke();
      }
    }

    function render() {
      renderRig();
      renderPhase();
      renderEnergy();

      const last = state.energyHistory[state.energyHistory.length - 1] || {
        dVerlet: 0,
        dEuler: 0,
      };
      timeEl.textContent = `${state.t.toFixed(2)} s`;
      e0El.textContent = state.e0.toFixed(4);
      verletDriftEl.textContent = Math.abs(last.dVerlet).toFixed(5);
      eulerDriftEl.textContent = Math.abs(last.dEuler).toFixed(5);
    }

    // Controls
    playBtn.textContent = state.running ? "Pause" : "Resume";
    playBtn.addEventListener("click", () => {
      state.running = !state.running;
      playBtn.textContent = state.running ? "Pause" : "Resume";
    });

    stepBtn.addEventListener("click", () => {
      state.running = false;
      playBtn.textContent = "Resume";
      stepPhysics();
      render();
    });

    resetBtn.addEventListener("click", () => {
      resetSim();
    });

    theta0El.addEventListener("input", () => {
      state.theta0 = Number(theta0El.value);
      theta0ValEl.textContent = `${state.theta0.toFixed(2)} rad`;
      resetSim();
    });

    p0El.addEventListener("input", () => {
      state.p0 = Number(p0El.value);
      p0ValEl.textContent = state.p0.toFixed(2);
      resetSim();
    });

    dtEl.addEventListener("input", () => {
      state.dt = Number(dtEl.value);
      dtValEl.textContent = `${state.dt.toFixed(3)} s`;
      resetSim();
    });

    gEl.addEventListener("input", () => {
      state.g = Number(gEl.value);
      gValEl.textContent = `${state.g.toFixed(2)} s²`;
      resetSim();
    });

    showEulerEl.addEventListener("change", () => {
      state.showEuler = showEulerEl.checked;
      render();
    });

    // Click inside phase space to launch trajectory from (theta, p)
    phaseCanvas.addEventListener("pointerdown", (e) => {
      const rect = phaseCanvas.getBoundingClientRect();
      const px = e.clientX - rect.left;
      const py = e.clientY - rect.top;
      const pBound = Math.max(7.5, Math.sqrt(4.5 * state.g) + 1.5);
      const th = clamp(-Math.PI + (px / rect.width) * (2 * Math.PI), -3.05, 3.05);
      const p = clamp(pBound - (py / rect.height) * (2 * pBound), -6.0, 6.0);
      state.theta0 = Number(th.toFixed(2));
      state.p0 = Number(p.toFixed(2));
      theta0El.value = String(state.theta0);
      theta0ValEl.textContent = `${state.theta0.toFixed(2)} rad`;
      p0El.value = String(state.p0);
      p0ValEl.textContent = state.p0.toFixed(2);
      resetSim();
    });

    resetSim();
    return {
      render,
      tick: () => {
        if (state.running) {
          stepPhysics();
          render();
        }
      },
    };
  }

  // -------------------------------------------------------------------------
  // LAB 4: SCHWARZSCHILD BLACK HOLE RAYTRACER & HÉNON-HEILES CHAOS LAB
  // -------------------------------------------------------------------------

  const YOSHIDA_CBRT2 = Math.cbrt(2);
  const YOSHIDA_W1 = 1 / (2 - YOSHIDA_CBRT2);
  const YOSHIDA_W0 = -YOSHIDA_CBRT2 / (2 - YOSHIDA_CBRT2);
  const YOSHIDA_C = [
    0.5 * YOSHIDA_W1,
    0.5 * (YOSHIDA_W0 + YOSHIDA_W1),
    0.5 * (YOSHIDA_W0 + YOSHIDA_W1),
    0.5 * YOSHIDA_W1,
  ];
  const YOSHIDA_D = [YOSHIDA_W1, YOSHIDA_W0, YOSHIDA_W1, 0];

  /** Analytical equatorial Kerr radii & critical impact parameters (M = 1). */
  function kerrRadii(spinA) {
    const M = 1.0;
    const a = clamp(spinA, -0.99, 0.99);
    const aAbs = Math.abs(a);
    const rPlus = M + Math.sqrt(Math.max(0, M * M - a * a));
    const rPhPro = 2.0 * M * (1.0 + Math.cos((2.0 / 3.0) * Math.acos(-aAbs / M)));
    const rPhRetro = 2.0 * M * (1.0 + Math.cos((2.0 / 3.0) * Math.acos(aAbs / M)));

    let bCritPos = 3.0 * Math.sqrt(3.0) * M;
    let bCritNeg = -3.0 * Math.sqrt(3.0) * M;
    if (aAbs > 1e-4) {
      // For a > 0, incoming ray at y = +b has L = -b < 0 (retrograde), y = -b has L = +b > 0 (prograde)
      const calcL = (rp, sgnA) =>
        -(rp * rp * rp - 3.0 * M * rp * rp + a * a * rp + a * a * M) /
        (sgnA * (rp - M));
      const lPro = calcL(rPhPro, a);
      const lRetro = calcL(rPhRetro, a);
      // Since y_incoming = -L, critical y coordinates are yCrit = -L
      const yA = -lPro;
      const yB = -lRetro;
      bCritPos = Math.max(yA, yB);
      bCritNeg = Math.min(yA, yB);
    }
    return { rPlus, rPhPro, rPhRetro, bCritPos, bCritNeg };
  }

  /** RK4 integration of an equatorial Kerr / Schwarzschild null geodesic from a finite distance (M = 1, E = 1). */
  function traceKerrNullRay(impactB, spinA = 0.0) {
    const M = 1.0;
    const a = clamp(spinA, -0.99, 0.99);
    const kr = kerrRadii(a);
    const x0 = -15.5;
    const y0 = impactB;
    const bAbs = Math.abs(impactB);
    const L = -impactB; // Incoming from -x toward +x: y > 0 implies L < 0

    let r = Math.hypot(x0, y0);
    let phi = Math.atan2(y0, x0);
    const radialSq = Math.max(
      0,
      1.0 + (a * a - L * L) / (r * r) + (2.0 * M * (L - a) * (L - a)) / (r * r * r)
    );
    let pr = -Math.sqrt(radialSq);

    const pts = [{ x: x0, y: y0 }];
    let rMin = r;
    let captured = false;
    let escaped = false;

    const deriv = (rr, ppr) => {
      const rSafe = Math.max(rr, kr.rPlus * 0.5);
      const invR = 1.0 / rSafe;
      const invR2 = invR * invR;
      const delta = Math.max(1e-5, rSafe * rSafe - 2.0 * M * rSafe + a * a);
      const dPhi = ((rSafe - 2.0 * M) * L + 2.0 * M * a) / (rSafe * delta);
      const dPr =
        (L * L - a * a) * invR2 * invR -
        3.0 * M * (L - a) * (L - a) * invR2 * invR2;
      return [ppr, dPhi, dPr];
    };

    const hBase = 0.08;
    for (let step = 0; step < 3000; step++) {
      const h = r < 5.5 ? hBase * 0.32 : hBase;

      const [k1r, k1p, k1pr] = deriv(r, pr);
      const [k2r, k2p, k2pr] = deriv(r + 0.5 * h * k1r, pr + 0.5 * h * k1pr);
      const [k3r, k3p, k3pr] = deriv(r + 0.5 * h * k2r, pr + 0.5 * h * k2pr);
      const [k4r, k4p, k4pr] = deriv(r + h * k3r, pr + h * k3pr);

      r += (h / 6.0) * (k1r + 2 * k2r + 2 * k3r + k4r);
      phi += (h / 6.0) * (k1p + 2 * k2p + 2 * k3p + k4p);
      pr += (h / 6.0) * (k1pr + 2 * k2pr + 2 * k3pr + k4pr);

      if (r < rMin) rMin = r;
      const x = r * Math.cos(phi);
      const y = r * Math.sin(phi);
      pts.push({ x, y });

      if (r <= kr.rPlus * 1.02) {
        captured = true;
        break;
      }
      if (r > 18.0 && pr > 0) {
        escaped = true;
        break;
      }
    }

    let deflectionRad = 0;
    if (escaped && pts.length >= 2) {
      const pEnd = pts[pts.length - 1];
      const pPrev = pts[pts.length - 2];
      const outAngle = Math.atan2(pEnd.y - pPrev.y, pEnd.x - pPrev.x);
      deflectionRad = Math.abs(outAngle);
      const totalSwept = Math.abs(phi - Math.atan2(y0, x0));
      if (totalSwept > Math.PI * 1.35) {
        deflectionRad = Math.max(0, totalSwept - Math.PI);
      }
    }

    return {
      b: impactB,
      bAbs,
      pts,
      rMin,
      captured,
      escaped,
      deflectionRad,
      deflectionDeg: (deflectionRad * 180) / Math.PI,
    };
  }

  /** Yoshida-4 symplectic Hénon-Heiles Poincaré section + Benettin MLE integrator. */
  function computeHenonHeilesRegime(energy) {
    const dt = 0.05;
    const ham = (x, y, px, py) =>
      0.5 * (px * px + py * py + x * x + y * y) + x * x * y - (y * y * y) / 3.0;

    const palette = ["#38bdf8", "#34d399", "#f59e0b", "#a78bfa", "#fb7185", "#2dd4bf"];
    // Choose initial y0 seeds strictly inside the accessible well at x = 0, py = 0
    const ySeeds =
      energy < 0.1
        ? [-0.30, -0.18, -0.05, 0.08, 0.22, 0.34]
        : energy < 0.14
        ? [-0.36, -0.22, -0.08, 0.06, 0.22, 0.38]
        : [-0.42, -0.26, -0.10, 0.05, 0.22, 0.40];

    const orbits = [];
    let maxDrift = 0;
    let totalCrossings = 0;
    let mleEstimate = 0;

    ySeeds.forEach((y0, orbIdx) => {
      const pxSq = 2.0 * energy - y0 * y0 + (2.0 / 3.0) * y0 * y0 * y0;
      if (pxSq <= 1e-5) return;

      let x = 0.0;
      let y = y0;
      let px = Math.sqrt(pxSq);
      let py = 0.0;
      const e0 = ham(x, y, px, py);

      // Tangent vector for Benettin MLE on representative chaotic/regular orbit (index 2)
      const trackMle = orbIdx === 2;
      let dx = 1e-6;
      let dy = 0.0;
      let dpx = 0.0;
      let dpy = 0.0;
      let logSum = 0.0;
      let mleTime = 0.0;

      const crossings = [];
      const trail = [];
      const steps = 4200;

      for (let s = 0; s < steps; s++) {
        const prevX = x;
        const prevY = y;
        const prevPy = py;

        for (let k = 0; k < 4; k++) {
          const c = YOSHIDA_C[k] * dt;
          const d = YOSHIDA_D[k] * dt;
          x += c * px;
          y += c * py;
          if (trackMle) {
            dx += c * dpx;
            dy += c * dpy;
          }
          if (d !== 0) {
            const fx = -x - 2.0 * x * y;
            const fy = -y - x * x + y * y;
            px += d * fx;
            py += d * fy;
            if (trackMle) {
              // Variational tangent map: dF/dx = -(1 + 2y), dF/dy = -2x, dG/dy = -(1 - 2y)
              const dfx = -(1.0 + 2.0 * y) * dx - 2.0 * x * dy;
              const dfy = -2.0 * x * dx - (1.0 - 2.0 * y) * dy;
              dpx += d * dfx;
              dpy += d * dfy;
            }
          }
        }

        // Guard against escape outside saddle for E = 1/6 numerical boundary
        if (x * x + y * y > 4.0) break;

        if (orbIdx === 2 && s < 1400 && s % 2 === 0) {
          trail.push({ x, y });
        }

        if (prevX < 0 && x >= 0 && px > 0) {
          const frac = -prevX / Math.max(x - prevX, 1e-12);
          const cy = prevY + frac * (y - prevY);
          const cpy = prevPy + frac * (py - prevPy);
          crossings.push({ y: cy, py: cpy });
          totalCrossings += 1;
        }

        if ((s + 1) % 40 === 0) {
          const drift = Math.abs(ham(x, y, px, py) - e0);
          if (drift > maxDrift) maxDrift = drift;
          if (trackMle) {
            const norm = Math.hypot(dx, dy, dpx, dpy);
            if (norm > 1e-15) {
              logSum += Math.log(norm / 1e-6);
              mleTime += 40 * dt;
              const inv = 1e-6 / norm;
              dx *= inv;
              dy *= inv;
              dpx *= inv;
              dpy *= inv;
            }
          }
        }
      }

      if (trackMle && mleTime > 0) {
        mleEstimate = logSum / mleTime; // finite-time estimate; may be slightly negative
      }
      orbits.push({ color: palette[orbIdx % palette.length], crossings, trail });
    });

    return { energy, orbits, maxDrift, totalCrossings, mleEstimate };
  }

  function initGrChaosLab() {
    const grCanvas = document.getElementById("gr-blackhole-canvas");
    const chaosCanvas = document.getElementById("chaos-henon-canvas");
    const chaosLabelEl = document.getElementById("chaos-canvas-label");
    const grHudEl = document.getElementById("gr-hud");
    const chaosHudEl = document.getElementById("chaos-hud");

    const spinSlider = document.getElementById("gr-spin-slider");
    const spinValEl = document.getElementById("gr-spin-val");
    const bSlider = document.getElementById("gr-b-slider");
    const bValEl = document.getElementById("gr-b-val");
    const bundleSlider = document.getElementById("gr-bundle-count");
    const bundleValEl = document.getElementById("gr-bundle-val");
    const showBundleEl = document.getElementById("gr-show-bundle");

    const fateEl = document.getElementById("metric-gr-fate");
    const deflectEl = document.getElementById("metric-gr-deflect");
    const rminEl = document.getElementById("metric-gr-rmin");
    const bcritEl = document.getElementById("metric-gr-bcrit");

    const showPoincareEl = document.getElementById("hh-show-poincare");
    const hhEnergyEl = document.getElementById("metric-hh-energy");
    const hhMleEl = document.getElementById("metric-hh-mle");
    const hhDriftEl = document.getElementById("metric-hh-drift");
    const hhCrossEl = document.getElementById("metric-hh-crossings");

    const HH_REGIMES = {
      regular: { energy: 1 / 12, label: "Regular KAM" },
      mixed: { energy: 1 / 8, label: "Mixed Islands + Web" },
      chaotic: { energy: 1 / 6, label: "Strongly Chaotic" },
    };

    const state = {
      spinA: Number(spinSlider.value),
      probeB: Number(bSlider.value),
      bundleCount: Number(bundleSlider.value),
      showBundle: showBundleEl.checked,
      hhKey: "regular",
      showPoincare: showPoincareEl.checked,
      hhCache: {},
    };

    function getHhData(key) {
      if (!state.hhCache[key]) {
        state.hhCache[key] = computeHenonHeilesRegime(HH_REGIMES[key].energy);
      }
      return state.hhCache[key];
    }

    function renderBlackHole() {
      const synced = syncCanvasSize(grCanvas);
      if (!synced) return;
      const { ctx, w, h } = synced;
      const kr = kerrRadii(state.spinA);

      const halfY = 12.5;
      const halfX = halfY * (w / h);
      const xMin = -halfX;
      const xMax = halfX;
      const yMin = -halfY;
      const yMax = halfY;
      const toSx = (x) => ((x - xMin) / (xMax - xMin)) * w;
      const toSy = (y) => ((yMax - y) / (yMax - yMin)) * h;
      const pxPerM = w / (xMax - xMin);

      ctx.fillStyle = "#060911";
      ctx.fillRect(0, 0, w, h);
      drawCartesianGrid(ctx, w, h, xMin, xMax, yMin, yMax);

      // Draw lensing bundle
      if (state.showBundle) {
        const n = state.bundleCount;
        for (let i = 0; i < n; i++) {
          const b = -9.5 + (19.0 * i) / Math.max(1, n - 1);
          if (Math.abs(b) < 0.35) continue;
          const ray = traceKerrNullRay(b, state.spinA);
          ctx.strokeStyle = ray.captured
            ? "rgba(251, 113, 133, 0.55)"
            : "rgba(56, 189, 248, 0.55)";
          ctx.lineWidth = 1.35;
          ctx.beginPath();
          ray.pts.forEach((pt, idx) => {
            const sx = toSx(pt.x);
            const sy = toSy(pt.y);
            if (idx === 0) ctx.moveTo(sx, sy);
            else ctx.lineTo(sx, sy);
          });
          ctx.stroke();
        }
      }

      // Draw asymmetric critical impact parameter guide lines y = bCritPos / bCritNeg
      ctx.strokeStyle = "rgba(245, 158, 11, 0.28)";
      ctx.lineWidth = 1;
      ctx.setLineDash([4, 4]);
      for (const yCrit of [kr.bCritPos, kr.bCritNeg]) {
        const sy = toSy(yCrit);
        ctx.beginPath();
        ctx.moveTo(0, sy);
        ctx.lineTo(w, sy);
        ctx.stroke();
      }
      ctx.setLineDash([]);

      // Highlighted probe ray
      const probe = traceKerrNullRay(state.probeB, state.spinA);
      ctx.save();
      ctx.strokeStyle = probe.captured ? "rgba(251, 113, 133, 0.35)" : "rgba(245, 158, 11, 0.32)";
      ctx.lineWidth = 6;
      ctx.beginPath();
      probe.pts.forEach((pt, idx) => {
        const sx = toSx(pt.x);
        const sy = toSy(pt.y);
        if (idx === 0) ctx.moveTo(sx, sy);
        else ctx.lineTo(sx, sy);
      });
      ctx.stroke();
      ctx.strokeStyle = probe.captured ? "#fb7185" : "#fbbf24";
      ctx.lineWidth = 2.4;
      ctx.stroke();
      ctx.restore();

      const ox = toSx(0);
      const oy = toSy(0);

      // Prograde (amber) and retrograde (violet) photon spheres
      ctx.lineWidth = 1.4;
      ctx.setLineDash([5, 4]);
      ctx.strokeStyle = "rgba(245, 158, 11, 0.85)";
      ctx.beginPath();
      ctx.arc(ox, oy, kr.rPhPro * pxPerM, 0, Math.PI * 2);
      ctx.stroke();
      if (Math.abs(state.spinA) > 0.01) {
        ctx.strokeStyle = "rgba(167, 139, 250, 0.8)";
        ctx.beginPath();
        ctx.arc(ox, oy, kr.rPhRetro * pxPerM, 0, Math.PI * 2);
        ctx.stroke();
      }
      ctx.setLineDash([]);

      // Event horizon glow & black disk r_+ = M + sqrt(M^2 - a^2)
      const grad = ctx.createRadialGradient(ox, oy, kr.rPlus * 0.9 * pxPerM, ox, oy, (kr.rPlus + 1.8) * pxPerM);
      grad.addColorStop(0, "rgba(245, 158, 11, 0.38)");
      grad.addColorStop(1, "rgba(245, 158, 11, 0.0)");
      ctx.fillStyle = grad;
      ctx.beginPath();
      ctx.arc(ox, oy, (kr.rPlus + 1.8) * pxPerM, 0, Math.PI * 2);
      ctx.fill();

      ctx.beginPath();
      ctx.arc(ox, oy, kr.rPlus * pxPerM, 0, Math.PI * 2);
      ctx.fillStyle = "#02040a";
      ctx.fill();
      ctx.strokeStyle = "#f59e0b";
      ctx.lineWidth = 2;
      ctx.stroke();

      // Update telemetry
      fateEl.textContent = probe.captured ? "CAPTURED" : probe.escaped ? "ESCAPED" : "UNRESOLVED";
      fateEl.className = `m-val ${probe.captured ? "coral" : probe.escaped ? "emerald" : "amber"}`;
      deflectEl.textContent = probe.captured
        ? "HORIZON"
        : !probe.escaped
        ? "UNRESOLVED"
        : `${probe.deflectionDeg.toFixed(1)}° (${probe.deflectionRad.toFixed(3)} rad)`;
      rminEl.textContent = probe.captured ? `< ${kr.rPlus.toFixed(2)} M` : `${probe.rMin.toFixed(2)} M`;
      bcritEl.textContent =
        Math.abs(state.spinA) > 0.01
          ? `+${kr.bCritPos.toFixed(2)} / ${kr.bCritNeg.toFixed(2)} M`
          : `${kr.bCritPos.toFixed(3)} M`;
      const einsteinDeg = ((4.0 / Math.max(probe.bAbs, 0.1)) * 180) / Math.PI;
      grHudEl.innerHTML = probe.captured
        ? `a=${state.spinA.toFixed(2)}M &middot; r<sub>ph</sub><sup>&plusmn;</sup>=(${kr.rPhPro.toFixed(2)}, ${kr.rPhRetro.toFixed(2)})M &middot; b=<strong>${probe.b.toFixed(2)}M</strong> &rarr; <strong>CAPTURED</strong>`
        : `a=${state.spinA.toFixed(2)}M &middot; r<sub>ph</sub><sup>&plusmn;</sup>=(${kr.rPhPro.toFixed(2)}, ${kr.rPhRetro.toFixed(2)})M &middot; &Delta;&phi;=<strong>${probe.deflectionDeg.toFixed(1)}&deg;</strong> (4M/b=${einsteinDeg.toFixed(1)}&deg;)`;
    }

    function renderChaos() {
      const synced = syncCanvasSize(chaosCanvas);
      if (!synced) return;
      const { ctx, w, h } = synced;
      const data = getHhData(state.hhKey);
      const E = data.energy;

      ctx.fillStyle = "#060911";
      ctx.fillRect(0, 0, w, h);

      if (state.showPoincare) {
        chaosLabelEl.innerHTML = "H&eacute;non&ndash;Heiles Poincar&eacute; Section (x = 0, p<sub>x</sub> &gt; 0)";
        const xMin = -0.75;
        const xMax = 1.1;
        const yMin = -0.75;
        const yMax = 0.75;
        const toSx = (v) => ((v - xMin) / (xMax - xMin)) * w;
        const toSy = (v) => ((yMax - v) / (yMax - yMin)) * h;
        drawCartesianGrid(ctx, w, h, xMin, xMax, yMin, yMax);

        // Draw energetic boundary curve py^2 + y^2 - (2/3)y^3 = 2E
        ctx.strokeStyle = "rgba(148, 163, 184, 0.42)";
        ctx.lineWidth = 1.4;
        for (const sgn of [1, -1]) {
          ctx.beginPath();
          let started = false;
          for (let i = 0; i <= 220; i++) {
            const y = xMin + ((xMax - xMin) * i) / 220;
            const py2 = 2.0 * E - y * y + (2.0 / 3.0) * y * y * y;
            if (py2 >= 0 && y <= 1.02) {
              const sx = toSx(y);
              const sy = toSy(sgn * Math.sqrt(py2));
              if (!started) {
                ctx.moveTo(sx, sy);
                started = true;
              } else {
                ctx.lineTo(sx, sy);
              }
            } else {
              started = false;
            }
          }
          ctx.stroke();
        }

        // Plot color-coded Poincaré surface-of-section crossings
        data.orbits.forEach((orb) => {
          ctx.fillStyle = orb.color;
          for (let i = 0; i < orb.crossings.length; i++) {
            const pt = orb.crossings[i];
            ctx.fillRect(toSx(pt.y) - 1.3, toSy(pt.py) - 1.3, 2.6, 2.6);
          }
        });
      } else {
        chaosLabelEl.innerHTML = "H&eacute;non&ndash;Heiles Configuration Orbit (x, y)";
        const bound = 1.15;
        const halfX = bound * (w / h);
        const toSx = (v) => ((v + halfX) / (2 * halfX)) * w;
        const toSy = (v) => ((bound - v) / (2 * bound)) * h;
        drawCartesianGrid(ctx, w, h, -halfX, halfX, -bound, bound);

        // Plot representative Yoshida-4 trajectory in (x, y)
        const mainOrb = data.orbits[2] || data.orbits[0];
        if (mainOrb && mainOrb.trail.length > 1) {
          ctx.strokeStyle = "rgba(56, 189, 248, 0.85)";
          ctx.lineWidth = 1.4;
          ctx.beginPath();
          mainOrb.trail.forEach((pt, idx) => {
            const sx = toSx(pt.x);
            const sy = toSy(pt.y);
            if (idx === 0) ctx.moveTo(sx, sy);
            else ctx.lineTo(sx, sy);
          });
          ctx.stroke();
        }
      }

      hhEnergyEl.textContent = E.toFixed(4);
      hhMleEl.textContent = data.mleEstimate.toExponential(1);
      hhMleEl.className = `m-val ${data.mleEstimate > 0.02 ? "coral" : "emerald"}`;
      hhDriftEl.textContent = data.maxDrift.toExponential(2);
      hhCrossEl.textContent = data.totalCrossings.toLocaleString();
      chaosHudEl.innerHTML = `Regime: <strong>${HH_REGIMES[state.hhKey].label}</strong> &middot; &lambda;(T) = <strong>${data.mleEstimate.toExponential(1)}</strong> &middot; Yoshida-4 |&Delta;E| = ${data.maxDrift.toExponential(1)}`;
    }

    function render() {
      renderBlackHole();
      renderChaos();
    }

    spinSlider.addEventListener("input", () => {
      state.spinA = Number(spinSlider.value);
      spinValEl.textContent = `${state.spinA.toFixed(2)} M`;
      renderBlackHole();
    });

    bSlider.addEventListener("input", () => {
      state.probeB = Number(bSlider.value);
      bValEl.textContent = `${state.probeB.toFixed(2)} M`;
      renderBlackHole();
    });

    bundleSlider.addEventListener("input", () => {
      state.bundleCount = Number(bundleSlider.value);
      bundleValEl.textContent = `${state.bundleCount} rays`;
      renderBlackHole();
    });

    showBundleEl.addEventListener("change", () => {
      state.showBundle = showBundleEl.checked;
      renderBlackHole();
    });

    grCanvas.addEventListener("pointerdown", (e) => {
      const rect = grCanvas.getBoundingClientRect();
      const py = e.clientY - rect.top;
      const wy = 12.5 - (py / rect.height) * 25.0;
      const bVal = clamp(wy, -10.5, 10.5);
      state.probeB = Number(bVal.toFixed(2));
      bSlider.value = String(state.probeB);
      bValEl.textContent = `${state.probeB.toFixed(2)} M`;
      renderBlackHole();
    });

    document.querySelectorAll("#panel-grchaos .preset-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const key = btn.dataset.hh;
        if (!HH_REGIMES[key]) return;
        document
          .querySelectorAll("#panel-grchaos .preset-btn")
          .forEach((b) => b.classList.toggle("active", b === btn));
        state.hhKey = key;
        renderChaos();
      });
    });

    showPoincareEl.addEventListener("change", () => {
      state.showPoincare = showPoincareEl.checked;
      renderChaos();
    });

    return { render };
  }

  // -------------------------------------------------------------------------
  // LAB 5: COMPLEX DOMAIN COLORING & ARGUMENT PRINCIPLE ZERO/POLE DETECTOR
  // -------------------------------------------------------------------------

  const COMPLEX_PRESETS = {
    "z3-minus-1": {
      formula: "f(z) = z³ − 1",
      desc: "3 simple zeros at 1, exp(±2πi/3)",
      evalC: (re, im) => {
        const r2 = re * re - im * im;
        const i2 = 2 * re * im;
        return [r2 * re - i2 * im - 1.0, r2 * im + i2 * re];
      },
    },
    mobius: {
      formula: "f(z) = (z − 1) / (z + 1)",
      desc: "1 simple zero at +1, 1 simple pole at −1",
      evalC: (re, im) => {
        const nr = re - 1.0;
        const ni = im;
        const dr = re + 1.0;
        const di = im;
        const denom = dr * dr + di * di;
        if (denom < 1e-18) return [1e9, 0];
        return [(nr * dr + ni * di) / denom, (ni * dr - nr * di) / denom];
      },
    },
    "sin-z": {
      formula: "f(z) = sin(z)",
      desc: "Entire periodic function with real zeros at kπ",
      evalC: (re, im) => {
        const clampedIm = clamp(im, -20, 20);
        return [Math.sin(re) * Math.cosh(clampedIm), Math.cos(re) * Math.sinh(clampedIm)];
      },
    },
    "z4-plus-1": {
      formula: "f(z) = z⁴ + 1",
      desc: "4 simple zeros at exp(i(π/4 + kπ/2))",
      evalC: (re, im) => {
        const r2 = re * re - im * im;
        const i2 = 2 * re * im;
        return [r2 * r2 - i2 * i2 + 1.0, 2 * r2 * i2];
      },
    },
  };

  function hsvToRgb(h, s, v) {
    const h6 = ((h % 1) + 1) % 1 * 6;
    const i = Math.floor(h6);
    const f = h6 - i;
    const p = v * (1 - s);
    const q = v * (1 - f * s);
    const t = v * (1 - (1 - f) * s);
    let r = 0, g = 0, b = 0;
    if (i === 0) { r = v; g = t; b = p; }
    else if (i === 1) { r = q; g = v; b = p; }
    else if (i === 2) { r = p; g = v; b = t; }
    else if (i === 3) { r = p; g = q; b = v; }
    else if (i === 4) { r = t; g = p; b = v; }
    else { r = v; g = p; b = q; }
    return [Math.round(r * 255), Math.round(g * 255), Math.round(b * 255)];
  }

  function wrapAngleDiff(d) {
    let x = d;
    while (x > Math.PI) x -= 2 * Math.PI;
    while (x <= -Math.PI) x += 2 * Math.PI;
    return x;
  }

  /** Zeros and poles of f in a box from the winding of its phase around the cells of an n x n grid.
   *
   *  Each edge gets one increment, which the two cells beside it use with opposite signs.  A zero on an edge,
   *  where the phase jumps by exactly pi, is therefore counted once.  The grid is moved by a fraction of a cell
   *  so that its lines avoid the axes, on which the zeros of simple functions lie.
   */
  function locateZerosAndPoles(evalC, b, n) {
    const hx = (b.xMax - b.xMin) / n;
    const hy = (b.yMax - b.yMin) / n;
    const x0 = b.xMin + 0.137 * hx;
    const y0 = b.yMin + 0.137 * hy;
    const phase = [];
    for (let j = 0; j < n; j++) {
      const row = new Float64Array(n);
      for (let i = 0; i < n; i++) {
        const [u, v] = evalC(x0 + i * hx, y0 + j * hy);
        row[i] = Math.atan2(v, u);
      }
      phase.push(row);
    }
    const right = (j, i) => wrapAngleDiff(phase[j][i + 1] - phase[j][i]);
    const up = (j, i) => wrapAngleDiff(phase[j + 1][i] - phase[j][i]);
    const zeros = [];
    const poles = [];
    let totalWinding = 0;
    for (let j = 0; j + 1 < n; j++) {
      for (let i = 0; i + 1 < n; i++) {
        const sum = right(j, i) + up(j, i + 1) - right(j + 1, i) - up(j, i);
        const wind = Math.round(sum / (2 * Math.PI));
        if (wind === 0) continue;
        totalWinding += wind;
        (wind > 0 ? zeros : poles).push({ re: x0 + (i + 0.5) * hx, im: y0 + (j + 0.5) * hy });
      }
    }
    return { zeros, poles, totalWinding };
  }

  function initComplexLab() {
    const canvas = document.getElementById("complex-canvas");
    const hudEl = document.getElementById("complex-hud");
    const formulaEl = document.getElementById("complex-formula");
    const descEl = document.getElementById("complex-desc");
    const showMarkersEl = document.getElementById("complex-show-markers");
    const showContoursEl = document.getElementById("complex-show-contours");
    const spanSlider = document.getElementById("complex-span");
    const spanValEl = document.getElementById("complex-span-val");
    const resetBtn = document.getElementById("complex-reset");

    const zerosEl = document.getElementById("metric-cx-zeros");
    const polesEl = document.getElementById("metric-cx-poles");
    const windingEl = document.getElementById("metric-cx-winding");
    const msEl = document.getElementById("metric-cx-ms");

    const state = {
      presetKey: "z3-minus-1",
      halfSpanY: Number(spanSlider.value),
      showMarkers: showMarkersEl.checked,
      showContours: showContoursEl.checked,
      bounds: { xMin: -2.5, xMax: 2.5, yMin: -2.5, yMax: 2.5 },
    };

    function render() {
      const synced = syncCanvasSize(canvas);
      if (!synced) return;
      const { ctx, w, h } = synced;
      const preset = COMPLEX_PRESETS[state.presetKey];

      const t0 = performance.now();
      const halfY = state.halfSpanY;
      const halfX = halfY * (w / h);
      const b = { xMin: -halfX, xMax: halfX, yMin: -halfY, yMax: halfY };
      state.bounds = b;

      // Render domain-coloring raster onto an offscreen canvas at crisp 1x logical resolution
      const off = document.createElement("canvas");
      off.width = w;
      off.height = h;
      const octx = off.getContext("2d");
      const img = octx.createImageData(w, h);
      const data = img.data;

      const dx = (b.xMax - b.xMin) / w;
      const dy = (b.yMax - b.yMin) / h;

      for (let py = 0; py < h; py++) {
        const im = b.yMax - (py + 0.5) * dy;
        const rowOff = py * w * 4;
        for (let px = 0; px < w; px++) {
          const re = b.xMin + (px + 0.5) * dx;
          const [u, v] = preset.evalC(re, im);
          const mag = Math.hypot(u, v);
          const arg = Math.atan2(v, u);
          const hue = (arg + Math.PI) / (2 * Math.PI);

          let val = 0.88;
          let sat = 0.84;
          if (!Number.isFinite(mag) || mag > 1e6) {
            sat = 0.1;
            val = 0.98;
          } else if (mag < 1e-6) {
            val = 0.08;
          } else {
            const log2m = Math.log2(mag);
            if (state.showContours) {
              const frac = log2m - Math.floor(log2m);
              val = 0.62 + 0.34 * Math.pow(frac, 0.55);
            }
            // Gently lighten very large moduli and darken near zeros
            const sigmoid = (2 / Math.PI) * Math.atan(0.45 * log2m);
            if (sigmoid > 0) {
              sat = clamp(0.88 - 0.52 * sigmoid, 0.2, 0.92);
            } else {
              val = clamp(val * (1.0 + 0.45 * sigmoid), 0.12, 0.96);
            }
          }

          const [rC, gC, bC] = hsvToRgb(hue, sat, val);
          const idx = rowOff + px * 4;
          data[idx] = rC;
          data[idx + 1] = gC;
          data[idx + 2] = bC;
          data[idx + 3] = 255;
        }
      }
      octx.putImageData(img, 0, 0);
      ctx.drawImage(off, 0, 0, w, h);

      // Subtle coordinate grid overlay
      drawCartesianGrid(ctx, w, h, b.xMin, b.xMax, b.yMin, b.yMax);

      const { zeros, poles, totalWinding } = locateZerosAndPoles(preset.evalC, b, 96);

      const toSx = (x) => ((x - b.xMin) / (b.xMax - b.xMin)) * w;
      const toSy = (y) => ((b.yMax - y) / (b.yMax - b.yMin)) * h;

      if (state.showMarkers) {
        zeros.forEach((pt) => {
          const sx = toSx(pt.re);
          const sy = toSy(pt.im);
          ctx.beginPath();
          ctx.arc(sx, sy, 8, 0, Math.PI * 2);
          ctx.fillStyle = "rgba(6, 9, 17, 0.72)";
          ctx.fill();
          ctx.lineWidth = 2.4;
          ctx.strokeStyle = "#34d399";
          ctx.stroke();
        });

        poles.forEach((pt) => {
          const sx = toSx(pt.re);
          const sy = toSy(pt.im);
          ctx.strokeStyle = "#fb7185";
          ctx.lineWidth = 2.4;
          ctx.beginPath();
          ctx.moveTo(sx - 7, sy - 7);
          ctx.lineTo(sx + 7, sy + 7);
          ctx.moveTo(sx + 7, sy - 7);
          ctx.lineTo(sx - 7, sy + 7);
          ctx.stroke();
        });
      }

      const elapsed = performance.now() - t0;
      formulaEl.textContent = preset.formula;
      descEl.textContent = preset.desc;
      zerosEl.textContent = String(zeros.length);
      polesEl.textContent = String(poles.length);
      windingEl.textContent = `${totalWinding >= 0 ? "+" : ""}${totalWinding}`;
      msEl.textContent = `${elapsed.toFixed(1)} ms`;
    }

    document.querySelectorAll("#panel-complex .preset-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const key = btn.dataset.complex;
        if (!COMPLEX_PRESETS[key]) return;
        document
          .querySelectorAll("#panel-complex .preset-btn")
          .forEach((b) => b.classList.toggle("active", b === btn));
        state.presetKey = key;
        render();
      });
    });

    showMarkersEl.addEventListener("change", () => {
      state.showMarkers = showMarkersEl.checked;
      render();
    });

    showContoursEl.addEventListener("change", () => {
      state.showContours = showContoursEl.checked;
      render();
    });

    spanSlider.addEventListener("input", () => {
      state.halfSpanY = Number(spanSlider.value);
      spanValEl.textContent = `±${state.halfSpanY.toFixed(2)}`;
      render();
    });

    resetBtn.addEventListener("click", () => {
      state.halfSpanY = 2.5;
      spanSlider.value = "2.50";
      spanValEl.textContent = "±2.50";
      render();
    });

    canvas.addEventListener("pointermove", (e) => {
      const rect = canvas.getBoundingClientRect();
      const px = e.clientX - rect.left;
      const py = e.clientY - rect.top;
      const b = state.bounds;
      const re = b.xMin + (px / rect.width) * (b.xMax - b.xMin);
      const im = b.yMax - (py / rect.height) * (b.yMax - b.yMin);
      const [u, v] = COMPLEX_PRESETS[state.presetKey].evalC(re, im);
      const mag = Math.hypot(u, v);
      const arg = Math.atan2(v, u);
      const deg = (arg * 180) / Math.PI;
      hudEl.innerHTML =
        `z = <strong>${re.toFixed(2)} ${im >= 0 ? "+" : "−"} ${Math.abs(im).toFixed(2)}i</strong> &middot; ` +
        `f(z) = ${u.toFixed(2)} ${v >= 0 ? "+" : "−"} ${Math.abs(v).toFixed(2)}i &middot; ` +
        `|f(z)| = <strong>${mag < 1e4 ? mag.toFixed(3) : mag.toExponential(2)}</strong> &middot; ` +
        `arg = ${arg.toFixed(2)} rad (${deg.toFixed(0)}&deg;)`;
    });

    return { render };
  }

  // -------------------------------------------------------------------------
  // LAB 6: 4D ANA-KATA POLYTOPE SLICER & FREEHAND CARTESIANET SKETCH PAD
  // -------------------------------------------------------------------------

  function buildPolytope4D(kind) {
    const verts = [];
    const edges = [];
    const faces = [];
    const cells = []; // 3-cells as vertex lists
    if (kind === "tesseract") {
      for (let m = 0; m < 16; m++) {
        verts.push([
          m & 1 ? 1 : -1,
          m & 2 ? 1 : -1,
          m & 4 ? 1 : -1,
          m & 8 ? 1 : -1,
        ]);
      }
      for (let i = 0; i < 16; i++) {
        for (let b = 0; b < 4; b++) {
          const j = i ^ (1 << b);
          if (i < j) edges.push([i, j]);
        }
      }
      // 8 cubic 3-cells: fix 1 axis
      for (let a = 0; a < 4; a++) {
        for (const side of [0, 1]) {
          cells.push([...Array(16).keys()].filter((m) => ((m >> a) & 1) === side));
        }
      }
      // 24 square 2-faces: fix 2 axes, vary remaining 2
      for (let a = 0; a < 4; a++) {
        for (let b = a + 1; b < 4; b++) {
          const other = [0, 1, 2, 3].filter((k) => k !== a && k !== b);
          for (const sa of [0, 1]) {
            for (const sb of [0, 1]) {
              const base = (sa << a) | (sb << b);
              const v00 = base;
              const v10 = base | (1 << other[0]);
              const v11 = base | (1 << other[0]) | (1 << other[1]);
              const v01 = base | (1 << other[1]);
              faces.push([v00, v10, v11, v01]);
            }
          }
        }
      }
    } else {
      // 16-Cell (4D Orthoplex): +-1.6 along each axis
      const s = 1.6;
      for (let a = 0; a < 4; a++) {
        for (const sgn of [-s, s]) {
          const v = [0, 0, 0, 0];
          v[a] = sgn;
          verts.push(v);
        }
      }
      for (let i = 0; i < 8; i++) {
        for (let j = i + 1; j < 8; j++) {
          if (Math.floor(i / 2) !== Math.floor(j / 2)) {
            edges.push([i, j]);
          }
        }
      }
      // 32 triangular 2-faces: pick 3 distinct axes and signs
      for (let i = 0; i < 8; i++) {
        for (let j = i + 1; j < 8; j++) {
          if (Math.floor(i / 2) === Math.floor(j / 2)) continue;
          for (let k = j + 1; k < 8; k++) {
            if (Math.floor(k / 2) === Math.floor(i / 2) || Math.floor(k / 2) === Math.floor(j / 2)) continue;
            faces.push([i, j, k]);
          }
        }
      }
      // 16 tetrahedral 3-cells: one vertex per axis
      for (let m = 0; m < 16; m++) {
        cells.push([0, 1, 2, 3].map((a) => 2 * a + ((m >> a) & 1)));
      }
    }
    return { verts, edges, faces, cells };
  }

  function rotateSO4(v, xy, xw, zw) {
    let [x, y, z, w] = v;
    const c1 = Math.cos(xy), s1 = Math.sin(xy);
    [x, y] = [c1 * x - s1 * y, s1 * x + c1 * y];
    const c2 = Math.cos(xw), s2 = Math.sin(xw);
    [x, w] = [c2 * x - s2 * w, s2 * x + c2 * w];
    const c3 = Math.cos(zw), s3 = Math.sin(zw);
    [z, w] = [c3 * z - s3 * w, s3 * z + c3 * w];
    return [x, y, z, w];
  }

  /**
   * Cross-section of a convex 4D polytope with the hyperplane w = w0.
   *
   * Vertices are classified as below, on or above the hyperplane (tolerance 1e-9, far above the rounding
   * error of the rotation).  The faces of the section then follow from incidence alone: a k-face that
   * has vertices strictly on both sides contributes one (k-1)-face, and a k-face lying in the hyperplane
   * contributes itself.  V, E and F are counted this way and are not adjusted to any expected value.
   */
  function slicePolytope4D(poly, rotVerts, w0) {
    const side = rotVerts.map((v) => {
      const d = v[3] - w0;
      return Math.abs(d) <= 1e-9 ? 0 : d > 0 ? 1 : -1;
    });
    const crosses = (f) => f.some((i) => side[i] > 0) && f.some((i) => side[i] < 0);
    const within = (f) => f.every((i) => side[i] === 0);

    const sliceVerts = [];
    const vertexOf = new Map(); // polytope vertex "i" or crossed edge "i:j" -> slice vertex
    side.forEach((s, i) => {
      if (s === 0) {
        vertexOf.set(`${i}`, sliceVerts.length);
        sliceVerts.push(rotVerts[i].slice(0, 3));
      }
    });
    const edgeKey = (i, j) => (i < j ? `${i}:${j}` : `${j}:${i}`);
    for (const [i, j] of poly.edges) {
      if (side[i] * side[j] >= 0) continue;
      const va = rotVerts[i];
      const vb = rotVerts[j];
      const t = (va[3] - w0) / (va[3] - vb[3]);
      vertexOf.set(edgeKey(i, j), sliceVerts.length);
      sliceVerts.push([0, 1, 2].map((k) => va[k] + t * (vb[k] - va[k])));
    }

    const sliceEdges = poly.edges
      .filter(within)
      .map(([i, j]) => [vertexOf.get(`${i}`), vertexOf.get(`${j}`)]);
    for (const face of poly.faces) {
      if (!crosses(face)) continue;
      const ends = [];
      face.forEach((i, k) => {
        const j = face[(k + 1) % face.length];
        if (side[i] === 0) ends.push(vertexOf.get(`${i}`));
        if (side[i] * side[j] < 0) ends.push(vertexOf.get(edgeKey(i, j)));
      });
      sliceEdges.push(ends); // a line crossing a convex polygon meets its boundary in two points
    }
    const faceCount = poly.cells.filter(crosses).length + poly.faces.filter(within).length;
    const chi = sliceVerts.length - sliceEdges.length + faceCount;
    return { sliceVerts, sliceEdges, faceCount, chi, solid: side.includes(1) && side.includes(-1) };
  }

  /**
   * 64x64 raster of a polyline in [-4, 4]^2, first row at the top, in the convention of the training data
   * (data_factory.rasterize_explicit_1d): the pixel value is 255 exp(-(d/s)^2), where d is the distance of
   * the pixel centre from the curve and s = 1.15 pixels.
   */
  function rasterizePolyline64(pts) {
    const size = 64;
    const pixel = 8 / size;
    const stroke = 1.15 * pixel;
    const out = new Uint8Array(size * size);
    if (pts.length === 0) return out;
    for (let r = 0; r < size; r++) {
      const y = 4 - (r + 0.5) * pixel;
      for (let c = 0; c < size; c++) {
        const x = -4 + (c + 0.5) * pixel;
        let d2 = Infinity;
        for (let i = 0; i < pts.length; i++) {
          const [ax, ay] = pts[i];
          const [bx, by] = pts[Math.min(i + 1, pts.length - 1)];
          const [ux, uy] = [bx - ax, by - ay];
          const len2 = ux * ux + uy * uy;
          const t = len2 > 0 ? clamp(((x - ax) * ux + (y - ay) * uy) / len2, 0, 1) : 0;
          const [ex, ey] = [x - ax - t * ux, y - ay - t * uy];
          d2 = Math.min(d2, ex * ex + ey * ey);
        }
        out[r * size + c] = Math.round(255 * Math.exp(-d2 / (stroke * stroke)));
      }
    }
    return out;
  }

  function initPolytope4dLab() {
    const p4Canvas = document.getElementById("poly4d-canvas");
    const sketchCanvas = document.getElementById("sketch-canvas");
    const rasterCanvas = document.getElementById("sketch-raster-canvas");
    const p4HudEl = document.getElementById("poly4d-hud");
    const sketchHudEl = document.getElementById("sketch-hud");

    const w0Slider = document.getElementById("poly4d-w0");
    const w0ValEl = document.getElementById("poly4d-w0-val");
    const xySlider = document.getElementById("poly4d-xy");
    const xyValEl = document.getElementById("poly4d-xy-val");
    const xwSlider = document.getElementById("poly4d-xw");
    const xwValEl = document.getElementById("poly4d-xw-val");
    const zwSlider = document.getElementById("poly4d-zw");
    const zwValEl = document.getElementById("poly4d-zw-val");

    const vertsEl = document.getElementById("metric-p4-verts");
    const edgesEl = document.getElementById("metric-p4-edges");
    const facesEl = document.getElementById("metric-p4-faces");
    const chiEl = document.getElementById("metric-p4-chi");
    const driftEl = document.getElementById("metric-p4-drift");
    const sketchPtsEl = document.getElementById("metric-sketch-pts");

    const clearBtn = document.getElementById("sketch-clear");
    const exportBtn = document.getElementById("sketch-export-json");

    // Initial sketch: y = 1.8 sin(x) + 0.25 x
    const defaultStroke = [];
    for (let i = 0; i < 64; i++) {
      const x = -3.4 + (6.8 * i) / 63;
      defaultStroke.push([x, 1.8 * Math.sin(x) + 0.25 * x]);
    }

    const state = {
      kind: "tesseract",
      w0: Number(w0Slider.value),
      xy: Number(xySlider.value),
      xw: Number(xwSlider.value),
      zw: Number(zwSlider.value),
      rawStroke: defaultStroke.slice(),
      drawing: false,
      resampled64: [],
      rasterU8: new Uint8Array(64 * 64),
      fittedCurve: null,
    };

    function resampleTo64(pts) {
      if (pts.length < 2) {
        const out = [];
        for (let i = 0; i < 64; i++) out.push([0, 0]);
        return out;
      }
      const cum = [0];
      for (let i = 1; i < pts.length; i++) {
        const d = Math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]);
        cum.push(cum[i - 1] + d);
      }
      const total = cum[cum.length - 1];
      if (total < 1e-6) {
        return Array.from({ length: 64 }, () => [pts[0][0], pts[0][1]]);
      }
      const out = [];
      let seg = 0;
      for (let k = 0; k < 64; k++) {
        const target = (total * k) / 63;
        while (seg < cum.length - 2 && cum[seg + 1] < target) seg++;
        const len = Math.max(1e-9, cum[seg + 1] - cum[seg]);
        const t = clamp((target - cum[seg]) / len, 0, 1);
        const x = pts[seg][0] + t * (pts[seg + 1][0] - pts[seg][0]);
        const y = pts[seg][1] + t * (pts[seg + 1][1] - pts[seg][1]);
        out.push([Number(x.toFixed(5)), Number(y.toFixed(5))]);
      }
      return out;
    }

    function updateRaster64(pts64) {
      state.rasterU8 = rasterizePolyline64(pts64);
      const rCtx = rasterCanvas.getContext("2d");
      const img = rCtx.createImageData(64, 64);
      state.rasterU8.forEach((v, i) => img.data.set([v, v, v, 255], 4 * i));
      rCtx.putImageData(img, 0, 0);
    }

    function project3DTo2D(x, y, z, w, h) {
      // Gentle isometric 3D camera tilt
      const ay = 0.52;
      const ax = 0.34;
      const x1 = x * Math.cos(ay) + z * Math.sin(ay);
      const z1 = -x * Math.sin(ay) + z * Math.cos(ay);
      const y2 = y * Math.cos(ax) - z1 * Math.sin(ax);
      const z2 = y * Math.sin(ax) + z1 * Math.cos(ax);
      const persp = 4.6 / Math.max(1.5, 4.6 - z2 * 0.45);
      const scale = Math.min(w, h) * 0.21 * persp;
      return [w * 0.5 + x1 * scale, h * 0.5 - y2 * scale];
    }

    function renderPoly4D() {
      const synced = syncCanvasSize(p4Canvas);
      if (!synced) return;
      const { ctx, w, h } = synced;
      ctx.fillStyle = "#060911";
      ctx.fillRect(0, 0, w, h);

      const poly = buildPolytope4D(state.kind);
      let maxDrift = 0;
      const rotVerts = poly.verts.map((v) => {
        const n0 = Math.hypot(v[0], v[1], v[2], v[3]);
        const r = rotateSO4(v, state.xy, state.xw, state.zw);
        const n1 = Math.hypot(r[0], r[1], r[2], r[3]);
        maxDrift = Math.max(maxDrift, Math.abs(n1 - n0));
        return r;
      });

      // Draw projected 4D wireframe (stereographic 4D -> 3D -> 2D)
      ctx.strokeStyle = "rgba(56, 189, 248, 0.28)";
      ctx.lineWidth = 1.1;
      for (const [i, j] of poly.edges) {
        const va = rotVerts[i];
        const vb = rotVerts[j];
        const pa = 2.8 / Math.max(0.8, 3.6 - va[3]);
        const pb = 2.8 / Math.max(0.8, 3.6 - vb[3]);
        const [x0, y0] = project3DTo2D(va[0] * pa, va[1] * pa, va[2] * pa, w, h);
        const [x1, y1] = project3DTo2D(vb[0] * pb, vb[1] * pb, vb[2] * pb, w, h);
        ctx.beginPath();
        ctx.moveTo(x0, y0);
        ctx.lineTo(x1, y1);
        ctx.stroke();
      }

      // Compute and draw the 3D hyperplane slice w = w0
      const { sliceVerts, sliceEdges, faceCount, chi, solid } = slicePolytope4D(poly, rotVerts, state.w0);
      ctx.strokeStyle = "#34d399";
      ctx.lineWidth = 2.2;
      for (const [a, b] of sliceEdges) {
        const va = sliceVerts[a];
        const vb = sliceVerts[b];
        const [x0, y0] = project3DTo2D(va[0], va[1], va[2], w, h);
        const [x1, y1] = project3DTo2D(vb[0], vb[1], vb[2], w, h);
        ctx.beginPath();
        ctx.moveTo(x0, y0);
        ctx.lineTo(x1, y1);
        ctx.stroke();
      }
      ctx.fillStyle = "#fbbf24";
      for (const v of sliceVerts) {
        const [sx, sy] = project3DTo2D(v[0], v[1], v[2], w, h);
        ctx.beginPath();
        ctx.arc(sx, sy, 3.2, 0, Math.PI * 2);
        ctx.fill();
      }

      vertsEl.textContent = String(sliceVerts.length);
      edgesEl.textContent = String(sliceEdges.length);
      facesEl.textContent = String(faceCount);
      chiEl.textContent = sliceVerts.length === 0 ? "empty" : String(chi);
      driftEl.textContent = maxDrift.toExponential(2);
      p4HudEl.innerHTML =
        `w<sub>0</sub> = <strong>${state.w0.toFixed(2)}</strong> &middot; ` +
        (sliceVerts.length === 0
          ? "the hyperplane misses the polytope"
          : `${solid ? "3D cross-section" : "tangent section"}: V &minus; E + F = ` +
            `${sliceVerts.length} &minus; ${sliceEdges.length} + ${faceCount} = <strong>${chi}</strong>`);
    }

    function renderSketch() {
      const synced = syncCanvasSize(sketchCanvas);
      if (!synced) return;
      const { ctx, w, h } = synced;
      ctx.fillStyle = "#060911";
      ctx.fillRect(0, 0, w, h);
      drawCartesianGrid(ctx, w, h, -4, 4, -4, 4);

      const toSx = (x) => ((x + 4) / 8) * w;
      const toSy = (y) => ((4 - y) / 8) * h;

      if (state.rawStroke.length >= 2) {
        ctx.strokeStyle = "rgba(56, 189, 248, 0.85)";
        ctx.lineWidth = 2.0;
        ctx.beginPath();
        state.rawStroke.forEach(([x, y], i) => {
          const sx = toSx(x);
          const sy = toSy(y);
          if (i === 0) ctx.moveTo(sx, sy);
          else ctx.lineTo(sx, sy);
        });
        ctx.stroke();
      }

      state.resampled64 = resampleTo64(state.rawStroke);
      updateRaster64(state.rawStroke.length >= 2 ? state.resampled64 : []);

      if (state.fittedCurve) {
        ctx.strokeStyle = "#a78bfa";
        ctx.lineWidth = 2.5;
        ctx.setLineDash([7, 5]);
        ctx.beginPath();
        let pen = false;
        for (const [x, y] of state.fittedCurve) {
          if (y === null) {
            pen = false;
            continue;
          }
          if (pen) ctx.lineTo(toSx(x), toSy(y));
          else ctx.moveTo(toSx(x), toSy(y));
          pen = true;
        }
        ctx.stroke();
        ctx.setLineDash([]);
      }

      ctx.fillStyle = "#f59e0b";
      for (const [x, y] of state.resampled64) {
        ctx.beginPath();
        ctx.arc(toSx(x), toSy(y), 2.4, 0, Math.PI * 2);
        ctx.fill();
      }

      const active = state.rawStroke.length >= 2;
      sketchPtsEl.textContent = active ? "64 pts · 64×64 u8" : "0 pts (draw curve)";
      sketchHudEl.innerHTML = active
        ? `Resampled <strong>64</strong> points by arc length in [-4, 4]&sup2;`
        : `Click and drag on the canvas to sketch a 2D curve`;
    }

    function render() {
      renderPoly4D();
      renderSketch();
    }

    document.querySelectorAll("#panel-polytope4d .preset-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const key = btn.dataset.poly4d;
        if (key !== "tesseract" && key !== "16cell") return;
        document
          .querySelectorAll("#panel-polytope4d .preset-btn")
          .forEach((b) => b.classList.toggle("active", b === btn));
        state.kind = key;
        renderPoly4D();
      });
    });

    const bindSlider = (el, valEl, key, suffix) => {
      el.addEventListener("input", () => {
        state[key] = Number(el.value);
        valEl.textContent = `${state[key].toFixed(2)}${suffix}`;
        renderPoly4D();
      });
    };
    bindSlider(w0Slider, w0ValEl, "w0", "");
    bindSlider(xySlider, xyValEl, "xy", " rad");
    bindSlider(xwSlider, xwValEl, "xw", " rad");
    bindSlider(zwSlider, zwValEl, "zw", " rad");

    const canvasToWorld = (e) => {
      const rect = sketchCanvas.getBoundingClientRect();
      const x = -4 + ((e.clientX - rect.left) / rect.width) * 8;
      const y = 4 - ((e.clientY - rect.top) / rect.height) * 8;
      return [clamp(x, -4, 4), clamp(y, -4, 4)];
    };

    sketchCanvas.addEventListener("pointerdown", (e) => {
      state.drawing = true;
      state.rawStroke = [canvasToWorld(e)];
      sketchInference.reset();
      renderSketch();
    });
    sketchCanvas.addEventListener("pointermove", (e) => {
      if (!state.drawing) return;
      state.rawStroke.push(canvasToWorld(e));
      renderSketch();
    });
    window.addEventListener("pointerup", () => {
      state.drawing = false;
    });

    clearBtn.addEventListener("click", () => {
      state.rawStroke = [];
      sketchInference.reset();
      renderSketch();
    });

    const sketchPayload = () => {
      let bin = "";
      for (let i = 0; i < state.rasterU8.length; i++) {
        bin += String.fromCharCode(state.rasterU8[i]);
      }
      return {
        task: "<TASK:SKETCH_2D>",
        points: state.resampled64,
        raster_shape: [64, 64],
        raster_u8_b64: btoa(bin),
      };
    };
    const sketchInference = initSketchInference(
      () => (state.rawStroke.length >= 2 ? sketchPayload() : null),
      (curve) => {
        state.fittedCurve = curve;
        renderSketch();
      }
    );

    exportBtn.addEventListener("click", () => {
      const blob = new Blob([JSON.stringify(sketchPayload(), null, 2)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = "cartesian_sketch_sample.json";
      a.click();
      URL.revokeObjectURL(url);
    });

    return { render };
  }

  // -------------------------------------------------------------------------
  // Engine Interface: calls to studio/server.py
  // -------------------------------------------------------------------------

  const engines = { info: null, ready: null };

  async function callApi(path, body) {
    const init = body === undefined
      ? {}
      : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
    const resp = await fetch(path, { ...init, cache: "no-store" });
    const isJson = (resp.headers.get("Content-Type") || "").startsWith("application/json");
    const data = isJson ? await resp.json() : null;
    if (!resp.ok || data === null) {
      throw new Error((data && data.error) || `the server answered HTTP ${resp.status}`);
    }
    return data;
  }

  /** Resolves to the health report, or null when the page has no Studio server behind it. */
  function connect() {
    if (!engines.ready) {
      engines.ready =
        location.protocol === "http:"
          ? callApi("/api/health").then(
              (info) => (engines.info = info.engines ? info : null),
              () => null
            )
          : Promise.resolve(null);
    }
    return engines.ready;
  }

  const ENGINE_KIND = {
    "rust-abscissa": "native",
    "lean-axioma-check": "native",
    "cpp-implicate-rt": "native",
    "python-fallback": "python",
    "python-template-fit": "fit",
  };
  const ENGINE_SHORT = {
    "rust-abscissa": "native Rust",
    "lean-axioma-check": "native Lean 4",
    "cpp-implicate-rt": "native C++",
    "python-fallback": "Python",
    "python-template-fit": "template fit",
    unavailable: "unavailable",
  };

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  /** Replace the content of a result box by an engine label and rows of [name, value]. */
  function showResult(box, engine, label, rows, note) {
    box.replaceChildren(el("span", `prov prov-${ENGINE_KIND[engine] || "none"}`, label));
    for (const [name, value] of rows) {
      const row = el("div", "result-row");
      row.append(el("span", "result-name", name), el("span", "result-value", value));
      box.append(row);
    }
    if (note) box.append(el("div", "result-note", note));
  }

  function showMessage(box, text, isError = false) {
    box.replaceChildren(el("div", isError ? "result-error" : "result-note", text));
  }

  const fmt = (v, digits = 10) => (v === null || v === undefined ? "undefined" : String(Number(v.toPrecision(digits))));
  /** Endpoints are printed in full: rounding them could move a bound inward. */
  const fmtBound = ([lo, hi]) => `[${lo === null ? "-∞" : lo}, ${hi === null ? "+∞" : hi}]`;

  function evalRows(out) {
    return [
      ["f(x)", out.expression_infix],
      [`f(${out.x})`, fmt(out.value)],
      [`f'(${out.x})`, fmt(out.derivative_value)],
      [`range on [${out.interval_domain.join(", ")}]`, out.interval_empty ? "f is undefined there" : fmtBound(out.interval_bound)],
    ];
  }

  const evalNote = (out) =>
    `Range: ${out.interval_method}.` + (out.defined_on_interval ? "" : " f may be undefined at some points of the interval.");

  const NO_SERVER = "No server: start studio/server.py and open the address it prints.";

  /** Lab 2: evaluate the current curve on the server and compare it with the JavaScript value. */
  function initGrabServerCheck(current) {
    const box = document.getElementById("grab-server-result");
    let timer = 0;
    let serial = 0;
    async function run() {
      const mine = ++serial;
      if (!(await connect())) {
        showMessage(box, NO_SERVER);
        return;
      }
      const { tokens, evalY } = current();
      try {
        const out = await callApi("/api/eval-expr", { prefix_tokens: tokens, x: 1, interval: [-4, 4] });
        if (mine !== serial) return; // a newer curve is already being evaluated
        const local = evalY(1);
        const diff = out.value === null ? "undefined" : Math.abs(local - out.value).toExponential(1);
        showResult(box, out.engine, out.engine_label, [...evalRows(out), ["|JavaScript − server| at x = 1", diff]], evalNote(out));
      } catch (err) {
        if (mine === serial) showMessage(box, err.message, true);
      }
    }
    return {
      schedule() {
        clearTimeout(timer);
        timer = setTimeout(run, 180);
      },
    };
  }

  /** Lab 6: send the sketch to /api/infer-sketch and overlay the accepted curve. */
  function initSketchInference(getPayload, setCurve) {
    const box = document.getElementById("sketch-result");
    const btn = document.getElementById("sketch-infer");
    let serial = 0;
    let intro = "";
    connect().then((info) => {
      const engine = info && info.engines.infer_sketch;
      btn.disabled = !info;
      btn.textContent = engine === "cpp-implicate-rt" ? "Decode with CartesiaNet" : "Fit Templates";
      intro = !info
        ? NO_SERVER
        : engine === "cpp-implicate-rt"
        ? `Decodes with the model file ${info.model.file} in the C++ runtime.`
        : "No model file is loaded. The server fits three fixed curve shapes by least squares; no neural network is involved.";
      showMessage(box, intro);
    });
    btn.addEventListener("click", async () => {
      const mine = ++serial;
      const payload = getPayload();
      setCurve(null);
      if (!payload) {
        showMessage(box, "Draw a curve first.");
        return;
      }
      btn.disabled = true;
      showMessage(box, "Computing…");
      try {
        const out = await callApi("/api/infer-sketch", payload);
        if (mine !== serial) return;
        const rows = [];
        const found = out.status === "fit" ? out : out.rejected_candidate;
        rows.push(["status", out.status === "fit" ? "fit" : "no fit"]);
        if (found) rows.push([out.status === "fit" ? "y" : "rejected candidate", found.expression_infix]);
        if (out.r2 !== null && out.r2 !== undefined) rows.push(["R² on the sketch", out.r2.toFixed(4)]);
        if (out.model) rows.push(["model", `${out.model.file}, SHA-256 ${out.model.sha256.slice(0, 12)}`]);
        if (out.model) rows.push(["raster used", out.raster_used ? "yes" : "no"]);
        showResult(box, out.engine, out.engine_label, rows, out.status === "fit" ? "" : `Not accepted: ${out.reason}.`);
        if (out.status === "fit") setCurve(out.curve);
      } catch (err) {
        if (mine === serial) showMessage(box, err.message, true);
      } finally {
        btn.disabled = false;
      }
    });
    return {
      reset() {
        serial += 1;
        setCurve(null);
        showMessage(box, intro); // the last result described another sketch
      },
    };
  }

  const EXAMPLE_CERTIFICATE = [
    "ORIG (add (mul (var x) (int 1)) (int 0))",
    "OPT (var x)",
    "STEPS 2",
    "STEP add_zero_r fwd - | (add (mul (var x) (int 1)) (int 0)) | (mul (var x) (int 1))",
    "STEP mul_one_r fwd - | (mul (var x) (int 1)) | (var x)",
  ].join("\n");

  function initEnginesPanel() {
    const badge = document.getElementById("engine-badge");
    const table = document.getElementById("engine-table");
    const evalBox = document.getElementById("eval-result");
    const certBox = document.getElementById("cert-result");
    const certText = document.getElementById("cert-text");
    certText.value = EXAMPLE_CERTIFICATE;

    connect().then((info) => {
      badge.className = `status-badge ${info ? "online" : "offline"}`;
      badge.textContent = info ? "Server connected" : "No server: JavaScript preview only";
      document.querySelectorAll("#panel-engines button").forEach((b) => (b.disabled = !info));
      if (!info) {
        showMessage(table, NO_SERVER);
        return;
      }
      const names = { eval_expr: "Expression evaluation", verify_rewrite: "Certificate checking", infer_sketch: "Sketch to expression" };
      table.replaceChildren();
      for (const [key, engine] of Object.entries(info.engines)) {
        const row = el("div", "result-row");
        row.append(el("span", "result-name", names[key] || key), el("span", `prov prov-${ENGINE_KIND[engine] || "none"}`, ENGINE_SHORT[engine] || engine));
        table.append(row);
      }
      for (const [key, bin] of Object.entries(info.binaries)) {
        const row = el("div", "result-row");
        row.append(el("span", "result-name", key), el("span", "result-value", bin.available ? bin.path : "not built"));
        table.append(row);
      }
    });

    document.getElementById("eval-run").addEventListener("click", async () => {
      const num = (id) => Number(document.getElementById(id).value);
      try {
        const out = await callApi("/api/eval-expr", {
          expression: document.getElementById("eval-expr").value,
          x: num("eval-x"),
          interval: [num("eval-lo"), num("eval-hi")],
        });
        showResult(evalBox, out.engine, out.engine_label, [...evalRows(out), ["f'(x)", out.derivative_infix]], evalNote(out));
      } catch (err) {
        showMessage(evalBox, err.message, true);
      }
    });

    document.getElementById("cert-run").addEventListener("click", async () => {
      try {
        const sent = certText.value;
        const out = await callApi("/api/verify-rewrite", { certificate: sent });
        if (certText.value !== sent) return; // the verdict is not about the text now on screen
        showResult(certBox, out.engine, out.engine_label, [["verdict", out.verified ? "accepted" : "rejected"]], out.verified ? out.stdout : out.stderr);
      } catch (err) {
        showMessage(certBox, err.message, true);
      }
    });
    certText.addEventListener("input", () => showMessage(certBox, "Not checked yet."));
    document.getElementById("cert-reset").addEventListener("click", () => {
      certText.value = EXAMPLE_CERTIFICATE;
      showMessage(certBox, "Example restored. Edit any line and check again to see it rejected.");
    });

    return { render() {} };
  }

  // -------------------------------------------------------------------------
  // Studio Bootstrap & Tab Coordinator
  // -------------------------------------------------------------------------

  function bootStudio() {
    const intervalLab = initIntervalLab();
    const grabLab = initGrabLab();
    const pendulumLab = initPendulumLab();
    const grChaosLab = initGrChaosLab();
    const complexLab = initComplexLab();
    const polytope4dLab = initPolytope4dLab();
    initEnginesPanel();

    let activeTab = "interval";

    function switchTab(tabName) {
      activeTab = tabName;
      document.querySelectorAll(".tab-btn").forEach((btn) => {
        const isTarget = btn.dataset.tab === tabName;
        btn.classList.toggle("active", isTarget);
        btn.setAttribute("aria-selected", String(isTarget));
        btn.tabIndex = isTarget ? 0 : -1;
      });
      document.querySelectorAll(".lab-panel").forEach((panel) => {
        panel.classList.toggle("active", panel.id === `panel-${tabName}`);
      });
      if (tabName === "interval") intervalLab.render();
      if (tabName === "grab") grabLab.render();
      if (tabName === "pendulum") pendulumLab.render();
      if (tabName === "grchaos") grChaosLab.render();
      if (tabName === "complex") complexLab.render();
      if (tabName === "polytope4d") polytope4dLab.render();
    }

    document.querySelectorAll(".tab-btn").forEach((btn) => {
      btn.addEventListener("click", () => switchTab(btn.dataset.tab));
    });

    // In the tab list the arrow keys, Home, End and the digits 1 to 7 select a tab.  Digits do nothing
    // elsewhere, so that speech input and browser shortcuts such as Ctrl+1 do not switch the lab.
    const tabs = Array.from(document.querySelectorAll(".tab-btn"));
    document.querySelector(".tab-nav").addEventListener("keydown", (e) => {
      if (e.ctrlKey || e.metaKey || e.altKey) return;
      const at = tabs.findIndex((t) => t.dataset.tab === activeTab);
      let to = -1;
      if (e.key === "ArrowRight") to = (at + 1) % tabs.length;
      else if (e.key === "ArrowLeft") to = (at + tabs.length - 1) % tabs.length;
      else if (e.key === "Home") to = 0;
      else if (e.key === "End") to = tabs.length - 1;
      else if (/^[1-7]$/.test(e.key)) to = Number(e.key) - 1;
      if (to < 0) return;
      e.preventDefault();
      switchTab(tabs[to].dataset.tab);
      tabs[to].focus();
    });

    window.addEventListener("resize", () => {
      if (activeTab === "interval") intervalLab.render();
      if (activeTab === "grab") grabLab.render();
      if (activeTab === "pendulum") pendulumLab.render();
      if (activeTab === "grchaos") grChaosLab.render();
      if (activeTab === "complex") complexLab.render();
      if (activeTab === "polytope4d") polytope4dLab.render();
    });

    // Initial render
    intervalLab.render();

    // Animation loop for symplectic pendulum lab
    let lastTick = performance.now();
    function frame(now) {
      if (activeTab === "pendulum" && now - lastTick >= 28) {
        pendulumLab.tick();
        lastTick = now;
      }
      window.requestAnimationFrame(frame);
    }
    window.requestAnimationFrame(frame);
  }

  if (typeof document === "undefined") {
    // Loaded by studio/tests/test_app.cjs under Node.
    module.exports = {
      IA, INTERVAL_PRESETS, GRAB_FAMILIES, buildPolytope4D, rotateSO4, slicePolytope4D, toImplicateNumTokens, traceKerrNullRay,
      rasterizePolyline64, COMPLEX_PRESETS, locateZerosAndPoles,
    };
  } else if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", bootStudio);
  } else {
    bootStudio();
  }
})();
