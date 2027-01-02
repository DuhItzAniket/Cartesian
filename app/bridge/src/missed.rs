//! Where a mesh of F(x, y, z) = 0 may have missed a part of the surface.
//!
//! The mesh finds only places where F changes its sign between two neighbouring points of the grid. Interval
//! arithmetic, the method of the plotter, can exclude a zero from a whole cell. The cells that it cannot
//! exclude, and that lie away from every triangle, are counted here: a part of the surface may be in them,
//! however large it is.

use std::sync::Arc;

use abscissa::{BranchChoice, Domain, Interval, Tape};
use cartesian_shapes::Grid;

/// Halvings of a cell along every axis before it is given up.
const HALVINGS: u32 = 2;
/// An evaluation with intervals takes about as long as so many with numbers.
const COST: u64 = 12;

#[derive(Debug, Clone, Copy, PartialEq, Default)]
pub struct Missed {
    /// Cells that neither hold a triangle nor touch one that does, and in which the equation may hold.
    pub cells: u64,
    /// Middle of one of them.
    pub example: Option<[f64; 3]>,
}

/// Cells from the first to before the second number on every axis.
#[derive(Clone, Copy)]
struct Block {
    from: [u32; 3],
    to: [u32; 3],
}

pub struct Search {
    grid: Grid,
    near: Vec<u64>,
    /// With each block the function as it is there: a minimum or an absolute value may be decided.
    stack: Vec<(Block, Arc<Tape>)>,
    found: Missed,
    done: u64,
}

impl Search {
    /// The tape has the inputs x, y and z. `vertices` and `triangles` are those of the mesh.
    pub fn new(tape: Tape, grid: &Grid, vertices: &[f64], triangles: &[u32]) -> Self {
        let cells = grid.cells.map(|n| n as usize);
        let mut search = Search {
            grid: *grid,
            near: vec![0; (cells[0] * cells[1] * cells[2]).div_ceil(64)],
            stack: Vec::new(),
            found: Missed::default(),
            done: 0,
        };
        let mut last = [u32::MAX; 3];
        for corners in triangles.as_chunks::<3>().0 {
            let cell: [u32; 3] = std::array::from_fn(|d| {
                let middle: f64 = corners
                    .iter()
                    .map(|&v| vertices[3 * v as usize + d])
                    .sum::<f64>()
                    / 3.0;
                let share = (middle - grid.low[d]) / (grid.high[d] - grid.low[d]);
                (share * f64::from(grid.cells[d])).clamp(0.0, f64::from(grid.cells[d] - 1)) as u32
            });
            if cell != last {
                search.mark_around(cell);
                last = cell;
            }
        }
        let whole = Block {
            from: [0; 3],
            to: grid.cells,
        };
        search.stack.push((whole, Arc::new(tape)));
        search
    }

    fn number(&self, cell: [u32; 3]) -> usize {
        let [nx, ny, _] = self.grid.cells.map(|n| n as usize);
        (cell[2] as usize * ny + cell[1] as usize) * nx + cell[0] as usize
    }

    fn mark_around(&mut self, cell: [u32; 3]) {
        let range =
            |d: usize| cell[d].saturating_sub(1)..=(cell[d] + 1).min(self.grid.cells[d] - 1);
        let [xs, ys, zs] = [range(0), range(1), range(2)];
        for z in zs {
            for y in ys.clone() {
                for x in xs.clone() {
                    let i = self.number([x, y, z]);
                    self.near[i / 64] |= 1 << (i % 64);
                }
            }
        }
    }

    /// Neighbouring blocks compute the plane between them from the same numbers, so nothing lies between.
    fn plane(&self, d: usize, i: u32) -> f64 {
        let (low, high, n) = (self.grid.low[d], self.grid.high[d], self.grid.cells[d]);
        if i == n {
            high
        } else {
            low + (high - low) * (f64::from(i) / f64::from(n))
        }
    }

    /// Works for about so many evaluations of the formula and returns whether that was the end.
    pub fn advance(&mut self, evaluations: u64) -> bool {
        let mut left = evaluations;
        while left > 0 {
            let Some((block, tape)) = self.stack.pop() else {
                return true;
            };
            left = left.saturating_sub(COST * self.look(block, &tape));
        }
        self.stack.is_empty()
    }

    /// Share of the box that was looked at.
    pub fn progress(&self) -> f64 {
        let all: u64 = self.grid.cells.iter().map(|&n| u64::from(n)).product();
        self.done as f64 / all as f64
    }

    pub fn result(&self) -> Missed {
        self.found
    }

    /// Returns the number of evaluations.
    fn look(&mut self, block: Block, tape: &Arc<Tape>) -> u64 {
        let size: u64 = (0..3)
            .map(|d| u64::from(block.to[d] - block.from[d]))
            .product();
        let single = size == 1;
        if single {
            let i = self.number(block.from);
            if self.near[i / 64] >> (i % 64) & 1 == 1 {
                self.done += 1;
                return 0;
            }
        }
        let bounds: [Interval; 3] = std::array::from_fn(|d| {
            Interval::new(self.plane(d, block.from[d]), self.plane(d, block.to[d]))
        });
        let (range, trace, domain) = tape.eval_interval_decorated(&bounds);
        if domain == Domain::Nowhere || !range.contains_zero() {
            self.done += size;
            return 1;
        }
        if single {
            self.done += 1;
            let mut evaluations = 1;
            if may_hold(tape, &bounds, HALVINGS, &mut evaluations) {
                self.found.cells += 1;
                self.found
                    .example
                    .get_or_insert(bounds.map(|b| 0.5 * (b.lo + b.hi)));
            }
            return evaluations;
        }
        // Most tapes have no minimum or maximum; they need no copy.
        let tape = if trace.iter().any(|(_, c)| *c != BranchChoice::Both) {
            Arc::new(tape.specialize_for_trace(&trace))
        } else {
            Arc::clone(tape)
        };
        let middle: [u32; 3] =
            std::array::from_fn(|d| block.from[d] + (block.to[d] - block.from[d]) / 2);
        for part in 0..8u32 {
            let upper = |d: usize| part >> d & 1 == 1;
            let child = Block {
                from: std::array::from_fn(|d| if upper(d) { middle[d] } else { block.from[d] }),
                to: std::array::from_fn(|d| if upper(d) { block.to[d] } else { middle[d] }),
            };
            if (0..3).all(|d| child.from[d] < child.to[d]) {
                self.stack.push((child, Arc::clone(&tape)));
            }
        }
        1
    }
}

/// Whether some part of the box cannot be excluded, also not by joint interval and affine arithmetic after
/// so many halvings.
fn may_hold(tape: &Tape, bounds: &[Interval; 3], halvings: u32, evaluations: &mut u64) -> bool {
    *evaluations += 3;
    let joint = tape.eval_hybrid(bounds);
    if joint.domain == Domain::Nowhere || !joint.range.contains_zero() {
        return false;
    }
    if halvings == 0 {
        return true;
    }
    (0..8).any(|part| {
        let half: [Interval; 3] = std::array::from_fn(|d| {
            let Interval { lo, hi, .. } = bounds[d];
            let middle = lo + 0.5 * (hi - lo);
            if part >> d & 1 == 1 {
                Interval::new(middle, hi)
            } else {
                Interval::new(lo, middle)
            }
        });
        may_hold(tape, &half, halvings - 1, evaluations)
    })
}
