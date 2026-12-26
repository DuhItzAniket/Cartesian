import Axioma.Calculus
import Axioma.Physics

/-!
  Axioma.Killing — Conserved quantities that arise from symmetries of the metric.

  Three separate results, all in exact arithmetic.

  1. Flat spacetime. For an affine vector field `ξ(x) = A x + b` the Killing equation is
     `η(A p, p) = 0` for all `p`. `flat_killing_iff` shows that this holds if and only if
     `η(ξ(x), p)` is constant along every discrete straight-line step `x ↦ x + h p`. The six
     boosts and rotations are given explicitly.
  2. Central forces. A kick `p ↦ p + F(q) q` with an arbitrary scalar function `F`, alternated
     with a drift `q ↦ q + h p`, conserves the angular momentum `q × p` exactly, for any step
     size and any number of steps. This covers leapfrog and Yoshida compositions.
  3. Schwarzschild spacetime, equatorial plane. The tangent of the energy `E = (1 - r_s/r) uᵗ`,
     of the angular momentum `L = r² uᵠ` and of the norm `g(u, u)` along the geodesic vector
     field vanishes identically. The equations are those of `geodesic_rhs` in
     `engines/spissitude/include/cartesian/gr_geodesic.hpp`.

  Result 3 concerns the differential equation. The Runge-Kutta integrator used by the C++ code
  does not conserve `E`, `L` and the norm exactly, and nothing here bounds its drift. Killing
  fields of a general metric, and curvature, are not formalised.
-/

namespace Axioma

open Lean.Grind

section Flat

variable {K : Type} [CommRing K]

def Vec4.add (u v : Vec4 K) : Vec4 K := ⟨u.x + v.x, u.y + v.y, u.z + v.z, u.w + v.w⟩
def Vec4.smul (c : K) (u : Vec4 K) : Vec4 K := ⟨c * u.x, c * u.y, c * u.z, c * u.w⟩

/-- An affine vector field on spacetime. -/
structure AffineField (K : Type) [CommRing K] where
  A : Vec4 K → Vec4 K
  b : Vec4 K
  map_add  : ∀ u v, A (u.add v) = (A u).add (A v)
  map_smul : ∀ c u, A (u.smul c) = (A u).smul c

def AffineField.at (ξ : AffineField K) (x : Vec4 K) : Vec4 K :=
  (ξ.A x).add ξ.b

/-- The Killing equation of the Minkowski metric for an affine field: the lowered matrix of `A`
    is antisymmetric, stated as the vanishing of its quadratic form. -/
def AffineField.IsKilling (ξ : AffineField K) : Prop :=
  ∀ p, minkowskiDot (ξ.A p) p = 0

/-- One step of size `h` along a straight line with constant momentum. -/
def freeStep (h : K) (s : Vec4 K × Vec4 K) : Vec4 K × Vec4 K :=
  (s.1.add (s.2.smul h), s.2)

/-- The Noether charge `η(ξ(x), p)`. -/
def AffineField.charge (ξ : AffineField K) (s : Vec4 K × Vec4 K) : K :=
  minkowskiDot (ξ.at s.1) s.2

private theorem charge_step (ξ : AffineField K) (h : K) (s : Vec4 K × Vec4 K) :
    ξ.charge (freeStep h s) = ξ.charge s + h * minkowskiDot (ξ.A s.2) s.2 := by
  obtain ⟨x, p⟩ := s
  simp only [AffineField.charge, AffineField.at, freeStep, ξ.map_add, ξ.map_smul]
  simp only [minkowskiDot, Vec4.add, Vec4.smul]
  grind

/-- **Killing equation and conservation.** An affine field satisfies the Killing equation exactly
    when its charge is conserved by every straight-line step. -/
theorem flat_killing_iff (ξ : AffineField K) :
    ξ.IsKilling ↔ ∀ (h : K) s, ξ.charge (freeStep h s) = ξ.charge s := by
  constructor
  · intro hk h s
    rw [charge_step, hk s.2]; grind
  · intro hc p
    have h1 := hc 1 (p, p)
    rw [charge_step] at h1
    simp only at h1
    grind

theorem flat_killing_n_steps (ξ : AffineField K) (hk : ξ.IsKilling) (h : K) :
    ∀ (n : Nat) (s0 : Vec4 K × Vec4 K),
      ξ.charge (Nat.repeat (freeStep h) n s0) = ξ.charge s0 :=
  invariant_preserved_n_steps (freeStep h) ξ.charge ((flat_killing_iff ξ).1 hk h)

/-- The ten-parameter family: boosts `(bx, by', bz)`, rotations `(rx, ry, rz)`, translation `b`. -/
def poincareField (bx by' bz rx ry rz : K) (b : Vec4 K) : AffineField K where
  A v := ⟨bx * v.w - rz * v.y + ry * v.z, by' * v.w + rz * v.x - rx * v.z,
          bz * v.w - ry * v.x + rx * v.y, bx * v.x + by' * v.y + bz * v.z⟩
  b := b
  map_add u v := by simp only [Vec4.add, Vec4.mk.injEq]; grind
  map_smul c u := by simp only [Vec4.smul, Vec4.mk.injEq]; grind

theorem poincareField_isKilling (bx by' bz rx ry rz : K) (b : Vec4 K) :
    (poincareField bx by' bz rx ry rz b).IsKilling := by
  intro p
  simp only [poincareField, minkowskiDot]
  grind

/-- A dilation is not a Killing field: its charge changes by `h η(p, p)`. -/
theorem dilation_not_killing :
    ¬ (⟨id, ⟨0, 0, 0, 0⟩, fun _ _ => rfl, fun _ _ => rfl⟩ : AffineField Int).IsKilling := by
  intro h
  exact absurd (h ⟨1, 0, 0, 0⟩) (by decide)

end Flat

/-! ### Angular momentum under central forces -/

section Central

variable {K : Type} [CommRing K]

structure Vec3 (K : Type := Int) where
  x : K
  y : K
  z : K
  deriving DecidableEq, Repr

/-- `a + c b`. -/
def Vec3.addScaled (a : Vec3 K) (c : K) (b : Vec3 K) : Vec3 K :=
  ⟨a.x + c * b.x, a.y + c * b.y, a.z + c * b.z⟩

def Vec3.cross (a b : Vec3 K) : Vec3 K :=
  ⟨a.y * b.z - a.z * b.y, a.z * b.x - a.x * b.z, a.x * b.y - a.y * b.x⟩

/-- A stage of a splitting integrator for a central force. The force on `q` is `F q • q`, where
    `F` may be any function, for example `-GM / |q|³` in the reals. -/
inductive CentralStage (K : Type) where
  | drift (c : K)
  | kick (F : Vec3 K → K)

def CentralStage.apply : CentralStage K → Vec3 K × Vec3 K → Vec3 K × Vec3 K
  | .drift c, (q, p) => (q.addScaled c p, p)
  | .kick F, (q, p) => (q, p.addScaled (F q) q)

def angularMomentum (s : Vec3 K × Vec3 K) : Vec3 K :=
  s.1.cross s.2

theorem CentralStage.preserves_angularMomentum (st : CentralStage K) (s : Vec3 K × Vec3 K) :
    angularMomentum (st.apply s) = angularMomentum s := by
  obtain ⟨q, p⟩ := s
  cases st with
  | drift c =>
      simp only [CentralStage.apply, angularMomentum, Vec3.cross, Vec3.addScaled, Vec3.mk.injEq]
      grind
  | kick F =>
      simp only [CentralStage.apply, angularMomentum, Vec3.cross, Vec3.addScaled, Vec3.mk.injEq]
      generalize F q = c
      grind

/-- One step of a splitting scheme: its stages applied from left to right. -/
def splittingStep (stages : List (CentralStage K)) (s : Vec3 K × Vec3 K) : Vec3 K × Vec3 K :=
  stages.foldl (fun s st => st.apply s) s

theorem splittingStep_preserves_angularMomentum (stages : List (CentralStage K)) :
    ∀ s, angularMomentum (splittingStep stages s) = angularMomentum s := by
  induction stages with
  | nil => intro s; rfl
  | cons st rest ih =>
      intro s
      show angularMomentum (splittingStep rest (st.apply s)) = _
      rw [ih, st.preserves_angularMomentum]

/-- **Exact discrete conservation of angular momentum** for every splitting scheme, step size,
    central force law and number of steps. -/
theorem splittingStep_n_preserves_angularMomentum (stages : List (CentralStage K)) :
    ∀ (n : Nat) (s0 : Vec3 K × Vec3 K),
      angularMomentum (Nat.repeat (splittingStep stages) n s0) = angularMomentum s0 :=
  invariant_preserved_n_steps (splittingStep stages) angularMomentum
    (splittingStep_preserves_angularMomentum stages)

end Central

/-! ### Schwarzschild geodesics in the equatorial plane -/

section Schwarzschild

variable {K : Type} [Field K]

/-- Reciprocal of a dual number. -/
def Dual.inv (a : Dual K) : Dual K := ⟨a.val⁻¹, -(a.der * (a.val⁻¹ * a.val⁻¹))⟩

/-- `Dual.inv` is a reciprocal, which determines its tangent. -/
theorem Dual.mul_inv (a : Dual K) (h : a.val ≠ 0) : Dual.mul a a.inv = Dual.const 1 := by
  have := Field.mul_inv_cancel h
  simp only [Dual.mul, Dual.inv, Dual.const, Dual.mk.injEq]
  grind

/-- The part of the geodesic state on which the invariants depend. -/
structure Equatorial (K : Type) where
  r  : K
  ut : K
  ur : K
  uφ : K

/-- The accelerations of `geodesic_rhs`, with `rs = 2M`. -/
def Equatorial.accel (rs : K) (s : Equatorial K) : K × K × K :=
  (-rs * (s.r * (s.r - rs))⁻¹ * s.ut * s.ur,
   -(rs / 2) * (s.r - rs) * (s.r⁻¹ * s.r⁻¹ * s.r⁻¹) * (s.ut * s.ut) +
     rs / 2 * (s.r * (s.r - rs))⁻¹ * (s.ur * s.ur) + (s.r - rs) * (s.uφ * s.uφ),
   -2 * s.r⁻¹ * s.ur * s.uφ)

/-- The state together with its rate of change along the geodesic flow, as dual numbers. -/
def Equatorial.flow (rs : K) (s : Equatorial K) : Equatorial (Dual K) :=
  let a := s.accel rs
  ⟨⟨s.r, s.ur⟩, ⟨s.ut, a.1⟩, ⟨s.ur, a.2.1⟩, ⟨s.uφ, a.2.2⟩⟩

/-- `f(r) = 1 - r_s / r`, evaluated on dual numbers. -/
def lapse (rs : K) (r : Dual K) : Dual K :=
  Dual.sub (Dual.const 1) (Dual.mul (Dual.const rs) r.inv)

/-- `E = f(r) uᵗ`, the charge of the time-translation Killing field. -/
def schwarzschildEnergy (rs : K) (s : Equatorial (Dual K)) : Dual K :=
  Dual.mul (lapse rs s.r) s.ut

/-- `L = r² uᵠ`, the charge of the axial Killing field. -/
def schwarzschildAngularMomentum (s : Equatorial (Dual K)) : Dual K :=
  Dual.mul (Dual.sq s.r) s.uφ

/-- `g(u, u) = -f (uᵗ)² + (uʳ)² / f + r² (uᵠ)²`. -/
def schwarzschildNorm (rs : K) (s : Equatorial (Dual K)) : Dual K :=
  Dual.add (Dual.sub (Dual.mul (lapse rs s.r).inv (Dual.sq s.ur))
    (Dual.mul (lapse rs s.r) (Dual.sq s.ut))) (Dual.mul (Dual.sq s.r) (Dual.sq s.uφ))

/-- The energy has zero rate of change along the flow, away from `r = 0` and the horizon. -/
theorem schwarzschild_energy_conserved (rs : K) (s : Equatorial K)
    (hr : s.r ≠ 0) (hh : s.r - rs ≠ 0) :
    (schwarzschildEnergy rs (s.flow rs)).der = 0 := by
  have h1 := Field.mul_inv_cancel hr
  have h2 := Field.mul_inv_cancel hh
  simp only [schwarzschildEnergy, lapse, Equatorial.flow, Equatorial.accel, Dual.mul, Dual.sub,
    Dual.const, Dual.inv, Field.inv_mul]
  generalize s.r⁻¹ = i at *
  generalize (s.r - rs)⁻¹ = j at *
  grind

/-- The angular momentum has zero rate of change along the flow. -/
theorem schwarzschild_angularMomentum_conserved (rs : K) (s : Equatorial K) (hr : s.r ≠ 0) :
    (schwarzschildAngularMomentum (s.flow rs)).der = 0 := by
  have h1 := Field.mul_inv_cancel hr
  simp only [schwarzschildAngularMomentum, Equatorial.flow, Equatorial.accel, Dual.mul, Dual.sq]
  generalize s.r⁻¹ = i at *
  grind

/-- The norm of the four-velocity has zero rate of change along the flow. -/
theorem schwarzschild_norm_conserved [IsCharP K 0] (rs : K) (s : Equatorial K)
    (hr : s.r ≠ 0) (hh : s.r - rs ≠ 0) :
    (schwarzschildNorm rs (s.flow rs)).der = 0 := by
  have h1 := Field.mul_inv_cancel hr
  have h2 := Field.mul_inv_cancel hh
  -- `1 / f = r / (r - rs)`
  have hf : (1 - rs * s.r⁻¹)⁻¹ = s.r * (s.r - rs)⁻¹ := by
    symm; apply Field.eq_inv_of_mul_eq_one; grind
  simp only [schwarzschildNorm, lapse, Equatorial.flow, Equatorial.accel, Dual.mul, Dual.sub,
    Dual.add, Dual.sq, Dual.const, Dual.inv, Field.inv_mul, hf]
  generalize s.r⁻¹ = i at *
  generalize (s.r - rs)⁻¹ = j at *
  grind

end Schwarzschild

end Axioma
