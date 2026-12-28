//! Which plain bars `|` open an absolute value and which close it.
//!
//! The bars between two brackets, commas or relations form a group and pair up within it. A bar with no
//! factor in front of it opens, and a bar with no factor behind it closes. A sign behind a bar counts as
//! no factor, unless the bars cannot pair up otherwise: `x|-3|`. A bar between two factors closes if the
//! rest still pairs up, so `|x|y|z|` is `|x|*y*|z|` and `|2|x|-3|` is `|2*|x| - 3|`. These two give a
//! warning because the other way is possible too. `|y - 2|x||` has only one reading and gives none.

use super::Warning;
use super::lex::{Item, Tok};

/// Replace the plain bars by opening and closing ones. Bars without a partner stay, and the parser
/// reports them.
pub(super) fn pair(items: &mut [Item], warnings: &mut Vec<Warning>) {
    let mut groups: Vec<Vec<usize>> = vec![Vec::new()];
    for i in 0..items.len() {
        let index = items[i].tok == Tok::Sub && i > 0 && matches!(items[i - 1].tok, Tok::Root(_));
        match items[i].tok {
            Tok::Bar => {
                if let Some(group) = groups.last_mut() {
                    group.push(i);
                }
            }
            Tok::Rel(_) | Tok::Comma | Tok::End => {
                let group = groups.last_mut().map(std::mem::take);
                resolve(items, &group.unwrap_or_default(), warnings);
            }
            Tok::Close(_) | Tok::CloseBar if groups.len() > 1 => {
                let group = groups.pop();
                resolve(items, &group.unwrap_or_default(), warnings);
            }
            Tok::Open(_) | Tok::OpenBar => groups.push(Vec::new()),
            _ if index => groups.push(Vec::new()),
            _ => {}
        }
    }
    // Brackets that are not closed.
    for group in groups {
        resolve(items, &group, warnings);
    }
}

#[derive(Clone, Copy, PartialEq, Eq)]
enum Next {
    Factor,
    Sign,
    Other,
}

/// The surroundings of a bar.
#[derive(Clone, Copy)]
struct Place {
    /// A factor ends in front of the bar. `None` if another bar stands there.
    after_factor: Option<bool>,
    next: Next,
}

impl Place {
    fn new(items: &[Item], i: usize) -> Self {
        let after_factor = match i.checked_sub(1).map(|p| &items[p].tok) {
            Some(Tok::Bar) => None,
            Some(Tok::Num(_) | Tok::Const(_) | Tok::Name(_) | Tok::Close(_) | Tok::CloseBar) => Some(true),
            _ => Some(false),
        };
        let next = match items.get(i + 1).map(|n| &n.tok) {
            Some(
                Tok::Num(_) | Tok::Const(_) | Tok::Name(_) | Tok::Func(_) | Tok::Open(_) | Tok::OpenBar | Tok::Bar
                | Tok::Frac | Tok::Root(_),
            ) => Next::Factor,
            Some(Tok::Plus | Tok::Minus) => Next::Sign,
            _ => Next::Other,
        };
        Place { after_factor, next }
    }

    /// Whether the bar may open and whether it may close, after a bar that closed or not.
    fn roles(self, closed: bool, signs: bool) -> (bool, bool) {
        if !self.after_factor.unwrap_or(closed) {
            return (true, false);
        }
        (self.next == Next::Factor || signs && self.next == Next::Sign, true)
    }
}

/// For every bar, number of open bars and role of the bar before: can the rest pair up?
struct Table {
    width: usize,
    possible: Vec<bool>,
}

impl Table {
    fn new(places: &[Place], signs: bool) -> Self {
        let n = places.len();
        let width = n / 2 + 2;
        let mut table = Table { width, possible: vec![false; (n + 1) * width * 2] };
        for closed in [false, true] {
            let last = table.index(n, 0, closed);
            table.possible[last] = true;
        }
        for i in (0..n).rev() {
            for depth in 0..width {
                for closed in [false, true] {
                    let (open, close) = table.choices(places, signs, i, depth, closed);
                    let here = table.index(i, depth, closed);
                    table.possible[here] = open || close;
                }
            }
        }
        table
    }

    fn index(&self, i: usize, depth: usize, closed: bool) -> usize {
        (i * self.width + depth) * 2 + closed as usize
    }

    /// Whether bar `i` can open and whether it can close so that the rest pairs up.
    fn choices(&self, places: &[Place], signs: bool, i: usize, depth: usize, closed: bool) -> (bool, bool) {
        let (open, close) = places[i].roles(closed, signs);
        (
            open && depth + 1 < self.width && self.possible[self.index(i + 1, depth + 1, false)],
            close && depth > 0 && self.possible[self.index(i + 1, depth - 1, true)],
        )
    }
}

fn resolve(items: &mut [Item], group: &[usize], warnings: &mut Vec<Warning>) {
    if group.is_empty() {
        return;
    }
    let places: Vec<Place> = group.iter().map(|&i| Place::new(items, i)).collect();
    let loose = Table::new(&places, true);
    for signs in [false, true] {
        let table = Table::new(&places, signs);
        if !table.possible[table.index(0, 0, false)] {
            continue;
        }
        let (mut depth, mut closed, mut unclear) = (0, false, None);
        for (k, &i) in group.iter().enumerate() {
            let (_, close) = table.choices(&places, signs, k, depth, closed);
            if places[k].roles(closed, false) == (true, true) && loose.choices(&places, true, k, depth, closed) == (true, true) {
                unclear = unclear.or(Some(items[i].at));
            }
            closed = close;
            depth = if close { depth - 1 } else { depth + 1 };
            items[i].tok = if close { Tok::CloseBar } else { Tok::OpenBar };
        }
        if let Some(position) = unclear {
            warnings.push(Warning {
                position,
                message: "The bars can be paired in more than one way. If the formula is read wrongly, write abs(...) or \\left| and \\right|.".to_string(),
            });
        }
        return;
    }
    // No pairing exists. Pair what can be paired from the left.
    let (mut open, mut closed) = (Vec::<usize>::new(), false);
    for (place, &i) in places.iter().zip(group) {
        closed = place.after_factor.unwrap_or(closed) && !open.is_empty();
        if closed {
            items[i].tok = Tok::CloseBar;
            if let Some(start) = open.pop() {
                items[start].tok = Tok::OpenBar;
            }
        } else {
            open.push(i);
        }
    }
}
