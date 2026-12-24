//! Complex Domain Coloring & Topological Zero/Pole Field Detector for Axis 2 (`Ordinate`).
//!
//! Evaluates a complex-analytic `Abscissa::Tape` over `[re_min, re_max] × [im_min, im_max]`
//! to produce:
//!   1. Structured domain-coloring pixel data (`phase`, `log_modulus`, `contour_band`, `rgb`)
//!      mapping `arg(f(z))` to hue and `ln|f(z)|` to lightness + octave contour lines.
//!   2. Automatic topological winding-cell zero and pole detection, refined via the Argument
//!      Principle contour integral and complex Newton-Raphson iteration on `f(z)` / `1/f(z)`.

use std::f64::consts::{LN_2, PI, TAU};

use abscissa::{Complex64, Tape, winding_number_zeros_minus_poles};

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

/// Classification of an isolated singularity / root detected by phase winding.
#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
pub enum SingularityKind {
    Zero,
    Pole,
}

/// Detected zero or pole candidate inside the complex viewport.
#[derive(Debug, Clone, Copy)]
pub struct SingularityCandidate {
    pub kind: SingularityKind,
    pub re: f64,
    pub im: f64,
    /// Signed integer order (`> 0` for zeros, `< 0` for poles).
    pub multiplicity: i32,
    /// Raw Argument Principle winding integral around the candidate cell.
    pub winding_estimate: f64,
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
}

/// Wrap an angle difference into `(-π, π]`.
#[inline]
fn wrap_pi(mut d: f64) -> f64 {
    while d > PI {
        d -= TAU;
    }
    while d <= -PI {
        d += TAU;
    }
    d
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

/// Refine a zero (`is_pole == false`) via `z <- z - f(z)/f'(z)` or a pole (`is_pole == true`)
/// via Newton on `1/f(z)`: `z <- z + f(z)/f'(z)`, keeping iterates inside `max_radius` of `seed`.
fn refine_singularity(
    tape: &Tape,
    seed: Complex64,
    is_pole: bool,
    max_radius: f64,
) -> Complex64 {
    let mut z = seed;
    for _ in 0..8 {
        let d = tape.eval_complex_dual(&[z], 0);
        if !d.val.is_finite() || !d.der.is_finite() || d.der.norm_sq() < 1e-30 {
            break;
        }
        let step = d.val / d.der;
        if !step.is_finite() {
            break;
        }
        let next = if is_pole { z + step } else { z - step };
        if (next - seed).abs() > max_radius {
            break;
        }
        z = next;
        if step.abs() < 1e-13 {
            break;
        }
    }
    z
}

/// Evaluate a 2D complex domain-coloring field and automatically detect zeros and poles
/// over `[re_bounds.0, re_bounds.1] × [im_bounds.0, im_bounds.1]`.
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

    // Topological phase-winding detection over every 2x2 pixel plaquette.
    let cell_diag = dx.hypot(dy);
    let contour_radius = 0.85 * cell_diag;
    let merge_radius = 1.75 * cell_diag;
    let mut candidates: Vec<SingularityCandidate> = Vec::new();

    for iy in 0..(h - 1) {
        for ix in 0..(w - 1) {
            let p00 = pixels[iy * w + ix];
            let p10 = pixels[iy * w + (ix + 1)];
            let p11 = pixels[(iy + 1) * w + (ix + 1)];
            let p01 = pixels[(iy + 1) * w + ix];

            let dphi = wrap_pi(p10.phase - p00.phase)
                + wrap_pi(p11.phase - p10.phase)
                + wrap_pi(p01.phase - p11.phase)
                + wrap_pi(p00.phase - p01.phase);
            let approx_w = dphi / TAU;

            // Also catch a zero/pole that landed near a pixel center with huge/tiny modulus.
            let strong_winding = approx_w.abs() >= 0.45;
            if !strong_winding {
                continue;
            }

            let center = Complex64::new(0.5 * (p00.re + p11.re), 0.5 * (p00.im + p11.im));
            let refined_w = winding_number_zeros_minus_poles(tape, center, contour_radius, 32);
            if !refined_w.is_finite() {
                continue;
            }
            let mult = refined_w.round() as i32;
            if mult == 0 || (refined_w - (mult as f64)).abs() > 0.25 {
                continue;
            }

            let is_pole = mult < 0;
            let refined_pos = refine_singularity(tape, center, is_pole, 1.5 * cell_diag);
            if refined_pos.re < re_bounds.0 - dx
                || refined_pos.re > re_bounds.1 + dx
                || refined_pos.im < im_bounds.0 - dy
                || refined_pos.im > im_bounds.1 + dy
            {
                continue;
            }

            let kind = if is_pole {
                SingularityKind::Pole
            } else {
                SingularityKind::Zero
            };

            // Deduplicate candidates within `merge_radius` of an existing candidate of the same kind.
            let dup = candidates.iter().any(|c| {
                c.kind == kind && (c.re - refined_pos.re).hypot(c.im - refined_pos.im) < merge_radius
            });
            if !dup {
                candidates.push(SingularityCandidate {
                    kind,
                    re: refined_pos.re,
                    im: refined_pos.im,
                    multiplicity: mult,
                    winding_estimate: refined_w,
                });
            }
        }
    }

    candidates.sort_by(|a, b| {
        a.kind
            .cmp(&b.kind)
            .then_with(|| a.re.total_cmp(&b.re))
            .then_with(|| a.im.total_cmp(&b.im))
    });

    ComplexDomainPlot {
        width: w,
        height: h,
        re_bounds,
        im_bounds,
        pixels,
        candidates,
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
}
