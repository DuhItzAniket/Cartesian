//! Domain colouring and location of zeros, poles and branch cuts for Axis 2 (`Ordinate`).
//!
//! [`complex_domain_plot`] evaluates a tape of one complex variable on a pixel grid (phase, log
//! modulus, contour shading, sRGB) and calls [`locate_singularities`] for the viewport.
//!
//! # What is proved
//!
//! [`locate_singularities`] subdivides the viewport and classifies rectangles with
//! `abscissa::complex::classify_region`. A candidate states the number of zeros minus poles in the
//! rectangle `enclosure` and, if marked `exact`, that only one kind is present; this is proved
//! under the floating-point assumptions stated in `abscissa::tape`. The position `re`, `im` is a
//! numerical refinement; only its membership in the enclosure is guaranteed. The union of the
//! candidate enclosures, `branch_cells` and `unresolved` contains every zero, every pole and every
//! point where a multivalued subterm meets its cut, inside the viewport. Regions in `unresolved`
//! are the remainder: nothing is claimed about them. Essential singularities, and functions using
//! `abs`, `min` or `max`, end up there. A zero lying on a branch cut is covered by `branch_cells`
//! or `unresolved` and does not appear as a candidate.
//!
//! The pixel values are ordinary floating-point evaluations.

use std::f64::consts::{LN_2, PI};

use abscissa::complex::{ComplexInterval, RegionClass, RegionReport, classify_region};
use abscissa::{Complex64, Interval, Tape};

/// Single evaluated pixel of a complex domain-coloring plot.
#[derive(Debug, Clone, Copy)]
pub struct ComplexPixel {
    pub re: f64,
    pub im: f64,
    pub value: Complex64,
    /// Principal argument `arg(f(z)) ∈ (-π, π]`.
    pub phase: f64,
    /// Clamped natural log modulus `ln(|f(z)|)`.
    pub log_modulus: f64,
    /// Periodic modulus contour shading factor in `[0.0, 1.0]`.
    pub contour_band: f64,
    /// 8-bit sRGB domain-coloring triplet `[R, G, B]`.
    pub rgb: [u8; 3],
}

/// Kind of a located point.
#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
pub enum SingularityKind {
    Zero,
    Pole,
}

/// Closed rectangle in the complex plane.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct ComplexCell {
    pub re0: f64,
    pub re1: f64,
    pub im0: f64,
    pub im1: f64,
}

impl ComplexCell {
    fn rect(&self) -> ComplexInterval {
        ComplexInterval::new(Interval::new(self.re0, self.re1), Interval::new(self.im0, self.im1))
    }

    fn center(&self) -> Complex64 {
        Complex64::new(0.5 * self.re0 + 0.5 * self.re1, 0.5 * self.im0 + 0.5 * self.im1)
    }

    pub fn contains(&self, z: Complex64) -> bool {
        self.re0 <= z.re && z.re <= self.re1 && self.im0 <= z.im && z.im <= self.im1
    }

    fn touches(&self, o: &Self) -> bool {
        self.re0 <= o.re1 && o.re0 <= self.re1 && self.im0 <= o.im1 && o.im0 <= self.im1
    }

    fn hull(&self, o: &Self) -> Self {
        Self {
            re0: self.re0.min(o.re0),
            re1: self.re1.max(o.re1),
            im0: self.im0.min(o.im0),
            im1: self.im1.max(o.im1),
        }
    }

    /// Four parts sharing an interior point. It is placed off centre so that the dividing lines
    /// do not run through the round numbers at which zeros and poles often lie.
    fn split(&self) -> [Self; 4] {
        const F: f64 = 0.487_304_687_5;
        let re = self.re0 + F * (self.re1 - self.re0);
        let im = self.im0 + F * (self.im1 - self.im0);
        [
            Self { re1: re, im1: im, ..*self },
            Self { re0: re, im1: im, ..*self },
            Self { re1: re, im0: im, ..*self },
            Self { re0: re, im0: im, ..*self },
        ]
    }
}

/// Zero or pole, or an unresolved cluster of several of the same kind.
#[derive(Debug, Clone, Copy)]
pub struct SingularityCandidate {
    pub kind: SingularityKind,
    /// Approximate position, from Newton's method. If several points are not separated, or the
    /// iteration fails, this is some point of the enclosure.
    pub re: f64,
    pub im: f64,
    /// Proved number of zeros minus poles inside `enclosure`, with multiplicity.
    pub multiplicity: i32,
    /// If `true`, `enclosure` is proved to contain no point of the other kind. Otherwise it may
    /// also contain zeros that cancel some of the poles, as for `sin(z) / z^2`, which has a simple
    /// pole at 0 written as a double pole times a zero.
    pub exact: bool,
    pub enclosure: ComplexCell,
}

/// Result of [`locate_singularities`]; see the module documentation.
#[derive(Debug, Clone, Default)]
pub struct SingularityMap {
    pub candidates: Vec<SingularityCandidate>,
    /// Cells in which a multivalued subterm is proved to be discontinuous across its cut.
    pub branch_cells: Vec<ComplexCell>,
    /// Cells about which nothing could be established.
    pub unresolved: Vec<ComplexCell>,
}

/// Output of [`complex_domain_plot`].
#[derive(Debug, Clone)]
pub struct ComplexDomainPlot {
    pub width: usize,
    pub height: usize,
    pub re_bounds: (f64, f64),
    pub im_bounds: (f64, f64),
    pub pixels: Vec<ComplexPixel>,
    pub candidates: Vec<SingularityCandidate>,
    pub branch_cells: Vec<ComplexCell>,
    pub unresolved: Vec<ComplexCell>,
}

/// Convert HSV (`h ∈ [0, 360)`, `s ∈ [0, 1]`, `v ∈ [0, 1]`) to 8-bit RGB.
fn hsv_to_rgb(h: f64, s: f64, v: f64) -> [u8; 3] {
    let h = h.rem_euclid(360.0);
    let c = v * s;
    let x = c * (1.0 - ((h / 60.0) % 2.0 - 1.0).abs());
    let m = v - c;
    let (r1, g1, b1) = if h < 60.0 {
        (c, x, 0.0)
    } else if h < 120.0 {
        (x, c, 0.0)
    } else if h < 180.0 {
        (0.0, c, x)
    } else if h < 240.0 {
        (0.0, x, c)
    } else if h < 300.0 {
        (x, 0.0, c)
    } else {
        (c, 0.0, x)
    };
    [
        ((r1 + m).clamp(0.0, 1.0) * 255.0).round() as u8,
        ((g1 + m).clamp(0.0, 1.0) * 255.0).round() as u8,
        ((b1 + m).clamp(0.0, 1.0) * 255.0).round() as u8,
    ]
}

fn colorize_complex(phase: f64, log_mod: f64) -> (f64, [u8; 3]) {
    // Hue from principal argument (-π, π] -> [0, 360)
    let hue = (phase + PI) * (180.0 / PI);
    // Smooth octave modulus contour band (log_2(|f(z)|) fractional part)
    let oct = (log_mod / LN_2).rem_euclid(1.0);
    let contour_band = 0.72 + 0.28 * oct;
    // Map log_mod smoothly into lightness/saturation: zeros darken, poles brighten
    let sig = 1.0 / (1.0 + (-0.35 * log_mod).exp()); // in (0, 1)
    let sat = (1.0 - 0.55 * (2.0 * sig - 1.0).max(0.0)).clamp(0.25, 1.0);
    let val = ((0.25 + 0.75 * sig) * contour_band).clamp(0.0, 1.0);
    (contour_band, hsv_to_rgb(hue, sat, val))
}

/// Newton iteration `z -= m f / f'` for a zero of multiplicity `m`, or `z += m f / f'` for a pole,
/// started at the centre of `cell`. `None` if it does not converge to a point of the cell.
fn refine(tape: &Tape, cell: &ComplexCell, kind: SingularityKind, multiplicity: u32) -> Option<Complex64> {
    let size = (cell.re1 - cell.re0).hypot(cell.im1 - cell.im0);
    let sign = if kind == SingularityKind::Zero { -1.0 } else { 1.0 };
    let factor = Complex64::from_real(sign * multiplicity as f64);
    let mut z = cell.center();
    for _ in 0..60 {
        let d = tape.eval_complex_dual(&[z], 0);
        if kind == SingularityKind::Zero && d.val == Complex64::zero() || !d.val.is_finite() {
            break;
        }
        let step = factor * d.val / d.der;
        if !step.is_finite() || step.abs() > 4.0 * size {
            return None;
        }
        z = z + step;
        if step.abs() <= 1e-14 * (z.abs() + size) {
            break;
        }
    }
    cell.contains(z).then_some(z)
}

/// Proved content of a cell with a nonzero number of zeros minus poles.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
struct Content {
    kind: SingularityKind,
    count: u32,
    exact: bool,
    /// Zeros of numerator and denominator. Comparing these, and not only their difference, shows
    /// whether a smaller region has lost a zero together with a pole.
    counts: Option<(u32, u32)>,
}

fn content_of(report: &RegionReport) -> Option<Content> {
    let counts = report.counts;
    match report.class {
        RegionClass::Holomorphic { zeros: Some(count) } if count > 0 => {
            Some(Content { kind: SingularityKind::Zero, count, exact: true, counts })
        }
        RegionClass::Pole { order, exact } => {
            Some(Content { kind: SingularityKind::Pole, count: order, exact, counts })
        }
        _ => None,
    }
}

struct Search<'a> {
    tape: &'a Tape,
    max_depth: u32,
    budget: usize,
    out: SingularityMap,
}

impl Search<'_> {
    fn classify(&mut self, cell: &ComplexCell) -> RegionReport {
        self.budget = self.budget.saturating_sub(1);
        classify_region(self.tape, cell.rect())
    }

    /// Candidate for a cell with known content, with the enclosure reduced to a small square
    /// around the refined position if that square can be shown to hold the whole content.
    fn candidate(&mut self, cell: ComplexCell, content: Content) -> SingularityCandidate {
        let mut enclosure = cell;
        let position = refine(self.tape, &cell, content.kind, content.count);
        if let Some(z) = position {
            let size = (cell.re1 - cell.re0).max(cell.im1 - cell.im0);
            for scale in [1e-9, 1e-6, 1e-3, 1e-1] {
                let r = scale * size;
                let square = ComplexCell { re0: z.re - r, re1: z.re + r, im0: z.im - r, im1: z.im + r };
                if square.re0 < square.re1
                    && square.im0 < square.im1
                    && content_of(&self.classify(&square)) == Some(content)
                {
                    enclosure = square;
                    break;
                }
            }
        }
        let z = position.unwrap_or_else(|| cell.center());
        let sign = if content.kind == SingularityKind::Zero { 1 } else { -1 };
        SingularityCandidate {
            kind: content.kind,
            re: z.re,
            im: z.im,
            multiplicity: sign * content.count as i32,
            exact: content.exact,
            enclosure,
        }
    }

    fn explore(&mut self, cell: ComplexCell, depth: u32) {
        let report = self.classify(&cell);
        let content = content_of(&report);
        let class = report.class;
        match class {
            RegionClass::Holomorphic { zeros: Some(0) } => return,
            // These operations are not holomorphic on any smaller region either.
            RegionClass::NonHolomorphic => {
                self.out.unresolved.push(cell);
                return;
            }
            _ => {}
        }
        // A single point is final once Newton's method finds it; otherwise a smaller cell provides a
        // better starting point.
        if let Some(single @ Content { kind, count: 1, exact: true, .. }) = content {
            if refine(self.tape, &cell, kind, 1).is_some() {
                let c = self.candidate(cell, single);
                self.out.candidates.push(c);
                return;
            }
        }
        if depth < self.max_depth && self.budget > 0 {
            // Work on a copy of the state so that a failed attempt to separate the points of a
            // cell with known content can be undone.
            let before = [self.out.candidates.len(), self.out.branch_cells.len(), self.out.unresolved.len()];
            for part in cell.split() {
                self.explore(part, depth + 1);
            }
            if self.out.unresolved.len() == before[2] || !content.is_some_and(|c| c.exact) {
                return;
            }
            self.out.candidates.truncate(before[0]);
            self.out.branch_cells.truncate(before[1]);
            self.out.unresolved.truncate(before[2]);
        }
        match (content, class) {
            (Some(content), _) => {
                let c = self.candidate(cell, content);
                self.out.candidates.push(c);
            }
            (None, RegionClass::BranchCut) => self.out.branch_cells.push(cell),
            _ => self.out.unresolved.push(cell),
        }
    }

    /// A zero or pole on a dividing line, or on the edge of the viewport, leaves the adjacent cells
    /// unresolved. Try again on enlarged bounding boxes of the connected groups of such cells.
    fn retry_groups(&mut self) {
        let mut cells = std::mem::take(&mut self.out.unresolved);
        while let Some(first) = cells.pop() {
            let mut group = vec![first];
            let mut next = 0;
            while next < group.len() {
                let current = group[next];
                next += 1;
                let mut i = 0;
                while i < cells.len() {
                    if cells[i].touches(&current) {
                        group.push(cells.swap_remove(i));
                    } else {
                        i += 1;
                    }
                }
            }
            let hull = group.iter().skip(1).fold(first, |acc, c| acc.hull(c));
            // A large group comes from a curve of undecided cells, not from an isolated point.
            let isolated = group.len() <= 16;
            if isolated {
                let (w, h) = (hull.re1 - hull.re0, hull.im1 - hull.im0);
                let grown = ComplexCell {
                    re0: hull.re0 - 0.31 * w,
                    re1: hull.re1 + 0.37 * w,
                    im0: hull.im0 - 0.29 * h,
                    im1: hull.im1 + 0.41 * h,
                };
                let report = self.classify(&grown);
                if report.class == (RegionClass::Holomorphic { zeros: Some(0) }) {
                    continue;
                }
                if let Some(content) = content_of(&report) {
                    let c = self.candidate(grown, content);
                    // Points of the enlarged box that were already found are not counted again.
                    let known = self.out.candidates.iter().any(|o| o.enclosure.touches(&c.enclosure));
                    if !known {
                        self.out.candidates.push(c);
                        continue;
                    }
                }
            }
            self.out.unresolved.extend(group);
        }
    }
}

/// Locate zeros, poles and branch cuts of a function of one complex variable in a rectangle, by
/// at most `max_depth` subdivisions. A zero or pole slightly outside the rectangle may be included,
/// but need not be. See the module documentation for the guarantees.
///
/// # Panics
///
/// Panics if the tape does not have exactly one input.
pub fn locate_singularities(
    tape: &Tape,
    re_bounds: (f64, f64),
    im_bounds: (f64, f64),
    max_depth: u32,
) -> SingularityMap {
    let root = ComplexCell { re0: re_bounds.0, re1: re_bounds.1, im0: im_bounds.0, im1: im_bounds.1 };
    // The budget bounds the work for functions with many undecidable regions.
    let mut search = Search { tape, max_depth, budget: 60_000, out: SingularityMap::default() };
    search.explore(root, 0);
    search.retry_groups();
    let mut out = search.out;
    out.candidates.sort_by(|a, b| {
        a.kind.cmp(&b.kind).then_with(|| a.re.total_cmp(&b.re)).then_with(|| a.im.total_cmp(&b.im))
    });
    out
}

/// Evaluate the domain-colouring field over `re_bounds × im_bounds` and locate zeros, poles and
/// branch cuts down to about the size of a pixel.
pub fn complex_domain_plot(
    tape: &Tape,
    re_bounds: (f64, f64),
    im_bounds: (f64, f64),
    width: usize,
    height: usize,
) -> ComplexDomainPlot {
    let w = width.max(4);
    let h = height.max(4);
    let dx = (re_bounds.1 - re_bounds.0) / (w as f64);
    let dy = (im_bounds.1 - im_bounds.0) / (h as f64);

    let mut pixels = Vec::with_capacity(w * h);
    for iy in 0..h {
        let im = im_bounds.0 + (iy as f64 + 0.5) * dy;
        for ix in 0..w {
            let re = re_bounds.0 + (ix as f64 + 0.5) * dx;
            let val = tape.eval_complex(&[Complex64::new(re, im)]);
            let phase = if val.is_finite() { val.arg() } else { 0.0 };
            let mag = val.abs();
            let log_modulus = if mag.is_finite() && mag > 0.0 {
                mag.ln().clamp(-40.0, 40.0)
            } else if mag == 0.0 {
                -40.0
            } else {
                40.0
            };
            let (contour_band, rgb) = colorize_complex(phase, log_modulus);
            pixels.push(ComplexPixel {
                re,
                im,
                value: val,
                phase,
                log_modulus,
                contour_band,
                rgb,
            });
        }
    }

    let depth = (w.max(h) as f64).log2().ceil() as u32;
    let map = locate_singularities(tape, re_bounds, im_bounds, depth);

    ComplexDomainPlot {
        width: w,
        height: h,
        re_bounds,
        im_bounds,
        pixels,
        candidates: map.candidates,
        branch_cells: map.branch_cells,
        unresolved: map.unresolved,
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use abscissa::parse_expr;

    #[test]
    fn domain_coloring_detects_all_three_cube_roots_of_unity() {
        let expr = parse_expr("z^3 - 1").unwrap();
        let tape = Tape::compile(&expr, &["z"]);
        let plot = complex_domain_plot(&tape, (-2.0, 2.0), (-2.0, 2.0), 48, 48);

        assert_eq!(plot.pixels.len(), 48 * 48);
        for px in &plot.pixels {
            assert!(px.phase >= -PI - 1e-12 && px.phase <= PI + 1e-12);
            assert!(px.log_modulus.is_finite());
            assert!(px.contour_band >= 0.0 && px.contour_band <= 1.0);
        }

        let zeros: Vec<&SingularityCandidate> = plot
            .candidates
            .iter()
            .filter(|c| c.kind == SingularityKind::Zero)
            .collect();
        let poles: Vec<&SingularityCandidate> = plot
            .candidates
            .iter()
            .filter(|c| c.kind == SingularityKind::Pole)
            .collect();

        assert_eq!(zeros.len(), 3, "expected 3 zeros for z^3 - 1, got {:?}", zeros);
        assert_eq!(poles.len(), 0, "expected 0 poles for z^3 - 1, got {:?}", poles);

        let expected = [
            (-0.5f64, -(3.0f64.sqrt()) / 2.0),
            (-0.5f64, (3.0f64.sqrt()) / 2.0),
            (1.0f64, 0.0f64),
        ];
        for &(er, ei) in &expected {
            let matched = zeros.iter().any(|z| {
                z.multiplicity == 1 && (z.re - er).hypot(z.im - ei) < 1e-6
            });
            assert!(
                matched,
                "missing expected cube root ({:.4}, {:.4}) in {:?}",
                er, ei, zeros
            );
        }
    }

    #[test]
    fn domain_coloring_separates_zero_and_pole_for_mobius_map() {
        let expr = parse_expr("(z - 1) / (z + 1)").unwrap();
        let tape = Tape::compile(&expr, &["z"]);
        let plot = complex_domain_plot(&tape, (-2.5, 2.5), (-2.5, 2.5), 52, 52);

        let zeros: Vec<&SingularityCandidate> = plot
            .candidates
            .iter()
            .filter(|c| c.kind == SingularityKind::Zero)
            .collect();
        let poles: Vec<&SingularityCandidate> = plot
            .candidates
            .iter()
            .filter(|c| c.kind == SingularityKind::Pole)
            .collect();

        assert_eq!(zeros.len(), 1, "expected 1 zero, got {:?}", zeros);
        assert_eq!(poles.len(), 1, "expected 1 pole, got {:?}", poles);
        assert_eq!(zeros[0].multiplicity, 1);
        assert_eq!(poles[0].multiplicity, -1);
        assert!((zeros[0].re - 1.0).hypot(zeros[0].im) < 1e-6);
        assert!((poles[0].re + 1.0).hypot(poles[0].im) < 1e-6);
    }

    fn locate(src: &str, half: f64, depth: u32) -> SingularityMap {
        let tape = Tape::compile(&parse_expr(src).unwrap(), &["z"]);
        locate_singularities(&tape, (-half, half), (-half, half), depth)
    }

    /// Expected kind, position and multiplicity of every candidate, in sorted order.
    fn assert_candidates(map: &SingularityMap, expected: &[(SingularityKind, f64, f64, i32)]) {
        assert_eq!(map.candidates.len(), expected.len(), "{:?}", map.candidates);
        for (c, &(kind, re, im, m)) in map.candidates.iter().zip(expected) {
            assert!(c.kind == kind && c.multiplicity == m, "{:?}", c);
            assert!((c.re - re).hypot(c.im - im) < 1e-7, "{:?}", c);
            // Published positions are rounded, so allow for that when testing containment.
            let e = c.enclosure;
            let near = |lo: f64, v: f64, hi: f64| lo - 1e-12 <= v && v <= hi + 1e-12;
            assert!(near(e.re0, re, e.re1) && near(e.im0, im, e.im1), "{:?}", c);
        }
    }

    #[test]
    fn close_zeros_and_poles_are_separated() {
        use SingularityKind::*;
        let m = locate("(z - 0.1) * (z + 0.1)", 2.0, 6);
        assert_candidates(&m, &[(Zero, -0.1, 0.0, 1), (Zero, 0.1, 0.0, 1)]);
        let m = locate("(z - 0.03) / (z + 0.03)", 2.0, 6);
        assert_candidates(&m, &[(Zero, 0.03, 0.0, 1), (Pole, -0.03, 0.0, -1)]);
        assert!(m.unresolved.is_empty());
        for (src, count) in [("(z - 0.1) * (z + 0.1)", 2), ("(z - 0.03) / (z + 0.03)", 2), ("sin(z) / z^2", 3)] {
            let tape = Tape::compile(&parse_expr(src).unwrap(), &["z"]);
            let plot = complex_domain_plot(&tape, (-4.0, 4.0), (-4.0, 4.0), 48, 48);
            assert_eq!(plot.candidates.len(), count, "{}: {:?}", src, plot.candidates);
        }
        let m = locate("sin(z) / z^2", 1.0, 6);
        assert_candidates(&m, &[(Pole, 0.0, 0.0, -1)]);
        assert!(!m.candidates[0].exact);
        let m = locate("(z - 1)^3 / z^2", 2.0, 6);
        assert_candidates(&m, &[(Zero, 1.0, 0.0, 3), (Pole, 0.0, 0.0, -2)]);
        // Two simple zeros closer together than the resolution are reported as one cluster.
        let m = locate("(z - 0.3) * (z - 0.3000001)", 2.0, 4);
        assert_eq!(m.candidates.iter().map(|c| c.multiplicity).sum::<i32>(), 2);
        assert!(m.unresolved.is_empty());
    }

    #[test]
    fn every_zero_and_pole_is_covered_at_any_depth() {
        // The cancelling pair must not be lost when the enclosure of the pole at 0 is reduced.
        for (src, points) in [
            ("sin(z) / z^2 * (z - 0.3) / (z - 0.32)", vec![0.0, 0.3, 0.32]),
            ("sin(z) / z^2 * (z - 0.1) / (z - 0.11)", vec![0.0, 0.1, 0.11]),
            ("(z - 0.5) / (z - 0.52) / (z + 0.5)", vec![0.5, 0.52, -0.5]),
            ("sqrt(z) * (z + 0.7)", vec![0.0, -0.7]),
        ] {
            let tape = Tape::compile(&parse_expr(src).unwrap(), &["z"]);
            for depth in 0..6 {
                let m = locate_singularities(&tape, (-1.0, 1.1), (-1.0, 1.05), depth);
                for &p in &points {
                    // The points are decimal numbers, so test a neighbour on either side as well.
                    let near = |c: &ComplexCell| c.re0 - 1e-12 <= p && p <= c.re1 + 1e-12 && c.im0 <= 0.0 && 0.0 <= c.im1;
                    let covered = m.candidates.iter().any(|c| near(&c.enclosure))
                        || m.branch_cells.iter().chain(&m.unresolved).any(near);
                    assert!(covered, "{} at depth {}: {} is lost in {:?}", src, depth, p, m);
                }
            }
        }
    }

    #[test]
    fn zeros_on_the_edge_of_the_viewport_are_found() {
        let z = SingularityKind::Zero;
        let m = locate("z^2 - 1", 1.0, 6);
        assert_candidates(&m, &[(z, -1.0, 0.0, 1), (z, 1.0, 0.0, 1)]);
        assert!(m.unresolved.is_empty());
        // The f64 constant PI is smaller than pi, so the zeros of sin at +-pi lie outside.
        let m = locate("sin(z)", PI, 6);
        assert_candidates(&m, &[(z, 0.0, 0.0, 1)]);
        let m = locate("sin(z)", PI.next_up(), 6);
        assert_candidates(&m, &[(z, -PI, 0.0, 1), (z, 0.0, 0.0, 1), (z, PI, 0.0, 1)]);
    }

    #[test]
    fn essential_singularity_is_reported_as_unresolved() {
        // Zeros at 1 / (k pi); no poles. The region around 0 cannot be decided.
        let m = locate("sin(1 / z)", 1.0, 7);
        // Zeros close to 0 may be reported as clusters, but never as poles.
        assert!(m.candidates.iter().all(|c| c.kind == SingularityKind::Zero && c.multiplicity > 0));
        for k in [1.0, -1.0, 2.0, -2.0, 3.0] {
            let want = 1.0 / (k * PI);
            assert!(m.candidates.iter().any(|c| (c.re - want).hypot(c.im) < 1e-7), "zero {} of {:?}", k, m.candidates);
        }
        assert!(m.unresolved.iter().any(|c| c.contains(Complex64::zero())));
        assert!(m.unresolved.iter().all(|c| c.center().abs() < 0.3));
    }

    #[test]
    fn branch_cuts_are_located() {
        let m = locate("ln(z)", 2.0, 6);
        assert_candidates(&m, &[(SingularityKind::Zero, 1.0, 0.0, 1)]);
        assert!(!m.branch_cells.is_empty() && m.unresolved.is_empty(), "{:?}", m.unresolved);
        for c in &m.branch_cells {
            assert!(c.re0 <= 0.0 && c.im0 < 0.0 && c.im1 > 0.0, "{:?} is off the cut", c);
        }
        // The cells cover the cut from -2 to 0.
        for k in 0..=200 {
            let z = Complex64::new(-2.0 + 0.01 * k as f64, 0.0);
            assert!(m.branch_cells.iter().any(|c| c.contains(z)), "{:?} not covered", z);
        }
    }
}
