"""Lean text of theories, proofs and single steps.

The templates are those of the specification with the changes recorded in DEVIATIONS.md. Every intermediate goal is
stated with `show`, every rewrite names its rule, its arguments and its context, and no search tactic is used. Lean
therefore checks the steps of the engine instead of finding its own.

Names. The theory `T12` becomes the namespace `T12`. A theorem of it has the id `T12.s3`; its statement is the constant
`T12.Stmt3` and its proofs are `T12.s3_1`, `T12.s3_2`, and so on.

The text is assembled only from the fixed words of this file, from `to_lean`, and from identifiers that pass `ident`.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from .engine import Action, Goal, Outcome, initial_goal
from .terms import (
    CONSTRUCTORS,
    CONSTRUCTORS_OF,
    LEAN_TYPE,
    SEL_RULES,
    FunDef,
    Rule,
    Term,
    TermError,
    Theorem,
    Theory,
    check_fun,
    def_rules,
    is_constructor,
    replace_at,
    size,
    substitute,
    subterm_at,
    to_lean,
    type_of,
    variables,
)

PRELUDE = """\
inductive Tree where
  | leaf : Tree
  | node : Tree → Nat → Tree → Tree

theorem sel_1 {α : Type} (x y : α) : cond true x y = x := rfl
theorem sel_2 {α : Type} (x y : α) : cond false x y = y := rfl

theorem boolCases (b : Bool) : b = true ∨ b = false :=
  match b with
  | true => Or.inl rfl
  | false => Or.inr rfl
"""

_IDENT = re.compile(r"(v|h|ih|f|lem|p|q|e|sel_|s|Stmt|T)[0-9]+(_[0-9]+)*")

# Lean names of the constructors in `induction` and `cases`.
_CASE_NAME = {
    "Z": "zero", "S": "succ", "NIL": "nil", "CONS": "cons",
    "FALSE": "false", "TRUE": "true", "LEAF": "leaf", "NODE": "node",
}  # fmt: skip

# The words of a rendered proof. A lemma arrives as text, so its proof is compared with this list before it is printed.
_PROOF_WORDS = frozenset(
    "intro show revert clear induction cases with refine exact have replace by fun nomatch rfl congrArg Eq.trans "
    "Or.elim boolCases symm trans true false zero succ nil cons leaf node Tree.leaf Tree.node cond z "
    "Nat Bool List Tree 0 1".split()
)
_PROOF_TOKEN = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.]*|\?_|:=|=>|::|[()\[\]:=|+·,.]|[ \n]+")

# Scripts of the Lean automation (`attempts` in `Prover/Server.lean`) use these words besides.
_AUTOMATION_WORDS = frozenset("simp simp_all grind omega decide generalizing fun_induction first done".split())
_SCRIPT_TOKEN = re.compile(rf"{_PROOF_TOKEN.pattern}|<;>|;")
# A script names variables, hypotheses and rules, but no theorem or statement, so that no proof can cite another one.
_LOCAL_NAME = re.compile(r"(v|h|ih|f|lem|q|e|sel_)[0-9]+(_[0-9]+)*")
_SCRIPT_OPTION = "set_option linter.all false in\n"

# Marks the open place of a context. Goals contain no `p` variables, and `to_lean` accepts this one.
_HOLE = ("p0",)


class RenderError(ValueError):
    """Input that the renderer refuses, such as an illegal name or a tree that does not fit its goals."""


@dataclass(frozen=True)
class ProofTree:
    """A closed goal. Either `closer` proves it, or `action` leads to `kids`, which are closed."""

    goal: Goal
    closer: str | None
    action: Action | None
    kids: tuple[ProofTree, ...]


# Names


def ident(name: str) -> str:
    """`name`, if it has one of the forms that the prover uses."""
    if not isinstance(name, str) or not _IDENT.fullmatch(name):
        raise RenderError(f"illegal identifier {name!r}")
    return name


def _numbers(t: Theorem) -> tuple[str, str]:
    theory, _, local = str(t.id).partition(".")
    if theory != t.theory or not re.fullmatch(r"T[0-9]+", theory) or not re.fullmatch(r"s[0-9]+", local):
        raise RenderError(f"illegal theorem id {t.id!r} in theory {t.theory!r}")
    return theory, local[1:]


def statement_name(t: Theorem) -> str:
    """`T12.Stmt3` for the theorem `T12.s3`."""
    theory, number = _numbers(t)
    return f"{theory}.Stmt{number}"


def proof_name(t: Theorem, index: int = 1) -> str:
    """`T12.s3_1` for the first proof of the theorem `T12.s3`."""
    theory, number = _numbers(t)
    return f"{theory}.{ident(f's{number}_{index:d}')}"


# Statements


def _type(ty: str) -> str:
    if ty not in LEAN_TYPE:
        raise RenderError(f"unknown type {ty!r}")
    return LEAN_TYPE[ty]


def _equation(lhs: Term, rhs: Term) -> str:
    return f"{to_lean(lhs)} = {to_lean(rhs)}"


def _forall(binders: Sequence[tuple[str, str]], premises: Sequence[str], conclusion: str, used: set[str]) -> str:
    """Variables that are not in `used` are printed as `_`, because the linter objects to an unused name."""
    names = [(ident(name) if name in used else "_", ty) for name, ty in binders]
    quantifier = " ".join(f"({name} : {_type(ty)})" for name, ty in names)
    return (f"∀ {quantifier}, " if quantifier else "") + " → ".join((*premises, conclusion))


def _rule_variables(rule: Rule) -> set[str]:
    """Free variables of the statement and variables bound by it."""
    sides = [rule.lhs, rule.rhs, *(side for b in rule.binders if b[0] == "prem" for side in b[1:])]
    return {x for side in sides for x in variables(side)}


def _rule_statement(rule: Rule) -> str:
    """Proposition proved by a lemma, a hypothesis or an induction hypothesis: variables first, then premises."""
    names = [(b[1], b[2]) for b in rule.binders if b[0] == "var"]
    premises = [_equation(b[1], b[2]) for b in rule.binders if b[0] == "prem"]
    if [b[0] for b in rule.binders] != ["var"] * len(names) + ["prem"] * len(premises):
        raise RenderError(f"{rule.name}: a premise precedes a variable")
    return _forall(names, premises, _equation(rule.lhs, rule.rhs), _rule_variables(rule))


def _parenthesised(text: str) -> str:
    return f"({text})" if "→" in text or text.startswith("∀") else text


def _goal_statement(g: Goal, assumed: Sequence[str] = ()) -> str:
    """Closed proposition that says that `g` holds, provided that the closed propositions `assumed` hold."""
    facts = (*g.hyps, *g.ihs)
    used = {*variables(g.lhs), *variables(g.rhs)}.union(*map(_rule_variables, facts))
    premises = [_parenthesised(text) for text in (*assumed, *map(_rule_statement, facts))]
    return _forall(g.vars, premises, _equation(g.lhs, g.rhs), used)


# Theories


def _check_proof_text(text: str) -> None:
    """Raises unless `text` consists of words and symbols that this module prints in proofs."""
    if not text.strip():
        raise RenderError("empty lemma proof")
    end = 0
    while end < len(text):
        token = _PROOF_TOKEN.match(text, end)
        if token is None:
            raise RenderError(f"illegal text in a lemma proof: {text[end : end + 40]!r}")
        word, end = token.group(), token.end()
        if word in _PROOF_WORDS or not (word[0].isalnum() or word[0] == "_"):
            continue
        # `h0.symm`, `e1.symm.trans`
        if not all(part in _PROOF_WORDS or _IDENT.fullmatch(part) for part in word.split(".")):
            raise RenderError(f"word {word!r} in a lemma proof")


def _definition(fd: FunDef) -> list[str]:
    name = ident(fd.name)
    lines = [f"def {name} : {' → '.join(_type(ty) for ty in (*fd.args, fd.ret))}"]
    for lhs, rhs in fd.eqs:
        used = set(variables(rhs))
        # The linter objects to a pattern variable that the right side does not use.
        patterns = [_pattern(p, used) for p in lhs[1:]]
        lines.append(f"  | {', '.join(patterns)} => {to_lean(rhs)}")
    for rule in def_rules(fd):
        binders = "".join(f" ({ident(x)} : {_type(ty)})" for _, x, ty in rule.binders)
        equation = _equation(rule.lhs, rule.rhs)
        lines.append(f"theorem {ident(rule.name)}{binders} : {equation} := by first | rfl | simp only [{name}]")
    return [*lines, ""]


def _pattern(p: Term, used: set[str]) -> str:
    """`to_lean` with `_` for the variables that are not in `used`."""
    unused = [x for x in variables(p) if x not in used]
    text = to_lean(p)
    for x in unused:
        text = re.sub(rf"\b{ident(x)}\b", "_", text)
    return text


def theory_source(theory: Theory) -> str:
    """Namespace with the definitions, their equations, the given lemmas with proofs, and one `Stmt` per theorem.

    The text refers to `PRELUDE`.
    """
    if not re.fullmatch(r"T[0-9]+", theory.id):
        raise RenderError(f"illegal theory name {theory.id!r}")
    funs: dict[str, FunDef] = {}
    lines = [f"namespace {theory.id}", ""]
    for fd in theory.funs:
        if fd.name in funs:
            raise RenderError(f"{fd.name} is defined twice")
        check_fun(fd, funs)
        funs[fd.name] = fd
        lines += _definition(fd)
    for lemma in theory.lemmas:
        rule = lemma.rule
        if not re.fullmatch(r"lem[0-9]+", rule.name):
            raise RenderError(f"illegal lemma name {rule.name!r}")
        _check_types(rule.lhs, rule.rhs, {b[1]: b[2] for b in rule.binders if b[0] == "var"}, funs)
        _check_proof_text(lemma.proof)
        lines.append(f"theorem {rule.name} : {_rule_statement(rule)} := by")
        lines += [f"  {line}" for line in lemma.proof.rstrip("\n").split("\n")]
        lines.append("")
    for t in theory.theorems:
        if t.theory != theory.id:
            raise RenderError(f"{t.id} does not belong to {theory.id}")
        types = dict(t.vars)
        if t.hyp is not None:
            _check_types(*t.hyp, types, funs)
        _check_types(t.lhs, t.rhs, types, funs)
        name = statement_name(t).partition(".")[2]
        lines.append(f"def {name} : Prop := {_goal_statement(initial_goal(t)[0])}")
    return "\n".join([*lines, "", f"end {theory.id}", ""])


def _check_types(lhs: Term, rhs: Term, types: Mapping[str, str], funs: Mapping[str, FunDef]) -> None:
    left, right = type_of(lhs, types, funs), type_of(rhs, types, funs)
    if left != right:
        raise TermError(f"equation between {left} and {right}")


# Proofs


def _replace_all(t: Term, old: Term, new: Term) -> Term:
    if t == old:
        return new
    return (t[0], *(_replace_all(a, old, new) for a in t[1:]))


def _context(t: Term) -> str:
    """Lean text of a term that contains `_HOLE`, which is printed as `z`."""
    return re.sub(r"\bp0\b", "z", to_lean(t))


def _clash(a: Term, b: Term) -> bool:
    """Whether different constructors stand at the same place of `a` and `b`."""
    if not (is_constructor(a) and is_constructor(b)):
        return False
    return a[0] != b[0] or any(_clash(x, y) for x, y in zip(a[1:], b[1:]))


def _indent(lines: Sequence[str]) -> list[str]:
    return [f"  {line}" for line in lines]


class _Renderer:
    """Turns the nodes of a proof into tactic lines."""

    def __init__(self, theory: Theory) -> None:
        self.funs = {fd.name: fd for fd in theory.funs}
        self.rules = {r.name: r for fd in theory.funs for r in def_rules(fd)}
        self.rules |= {r.name: r for r in SEL_RULES}

    def tree(self, node: ProofTree) -> list[str]:
        g = node.goal
        head = f"show {_equation(g.lhs, g.rhs)}"
        if node.closer is not None:
            if node.action is not None or node.kids:
                raise RenderError("a node has both a closer and an action")
            return [head, self.closer(g, node.closer)]
        if node.action is None:
            raise RenderError("a node has neither a closer nor an action")
        return [head, *self.step(g, node.action, [k.goal for k in node.kids], [self.tree(k) for k in node.kids])]

    def closer(self, g: Goal, closer: str) -> str:
        facts = [r for r in (*g.hyps, *g.ihs) if not r.binders]
        if closer == "rfl" and g.lhs == g.rhs:
            return "exact rfl"
        if closer == "hyp":
            for r in facts:
                if (r.lhs, r.rhs) == (g.lhs, g.rhs):
                    return f"exact {ident(r.name)}"
                if (r.rhs, r.lhs) == (g.lhs, g.rhs):
                    return f"exact {ident(r.name)}.symm"
        if closer == "absurd":
            for r in facts:
                if _clash(r.lhs, r.rhs):
                    return f"exact nomatch {ident(r.name)}"
        raise RenderError(f"closer {closer!r} does not apply to {_equation(g.lhs, g.rhs)}")

    def step(self, g: Goal, a: Action, kids: Sequence[Goal], proofs: Sequence[list[str]]) -> list[str]:
        """Lines that perform `a` on `g`, with the lines in `proofs` at the places of the goals `kids`."""
        method = {
            "ind": self.cases, "cas": self.cases, "split": self.split, "rw": self.rw, "norm": self.norm,
            "cong": self.cong,
        }.get(a.kind)  # fmt: skip
        if method is None:
            raise RenderError(f"unknown action {a.kind!r}")
        return method(g, a, kids, proofs)

    # Induction and case analysis

    def cases(self, g: Goal, a: Action, kids: Sequence[Goal], proofs: Sequence[list[str]]) -> list[str]:
        types = dict(g.vars)
        if a.src not in types:
            raise RenderError(f"{a.kind} on {a.src!r}, which is not a variable of the goal")
        var = ident(a.src)
        constructors = CONSTRUCTORS_OF[types[var]]
        if len(kids) != len(constructors):
            raise RenderError(f"{a.kind} on {var}: {len(kids)} subgoals")
        lines, intro = [], ""
        kept = {r.name for r in g.ihs}
        if a.kind == "ind":
            touched = {var, *a.gen}
            hyps = [ident(r.name) for r in g.hyps if touched & {*variables(r.lhs), *variables(r.rhs)}]
            gen = [ident(x) for x in a.gen]
            kept -= set(a.clear)
            if a.clear:
                lines.append(f"clear {' '.join(map(ident, a.clear))}")
            lines += [f"revert {x}" for x in (*reversed(hyps), *reversed(gen))]
            intro = " ".join((*gen, *hyps))
        lines.append(f"{'induction' if a.kind == 'ind' else 'cases'} {var} with")
        others = set(types) - {var}
        for head, kid, proof in zip(constructors, kids, proofs):
            fields = [(x, ty) for x, ty in kid.vars if x not in others]
            if tuple(ty for _, ty in fields) != CONSTRUCTORS[head][1]:
                raise RenderError(f"{a.kind} on {var}: new variables {fields} for {head}")
            names = [ident(x) for x, _ in fields]
            if a.kind == "ind":
                names += [ident(r.name) for r in kid.ihs if r.name not in kept]
            lines.append(" ".join(("|", _CASE_NAME[head], *names, "=>")))
            lines += _indent([f"intro {intro}", *proof] if intro else proof)
        return lines

    # Case analysis on a Boolean term

    def split(self, g: Goal, a: Action, kids: Sequence[Goal], proofs: Sequence[list[str]]) -> list[str]:
        test = self.at(g.lhs, g.rhs, a.pos)
        if len(kids) != 2:
            raise RenderError(f"split with {len(kids)} subgoals")
        old = {r.name for r in g.hyps}
        names = []
        for kid in kids:
            new = [r.name for r in kid.hyps if r.name not in old]
            if len(new) != 1:
                raise RenderError(f"split adds the hypotheses {new}")
            names.append(ident(new[0]))
        lines = [f"refine Or.elim (boolCases {to_lean(test)}) (fun {names[0]} => ?_) (fun {names[1]} => ?_)"]
        for value, name, proof in zip((("TRUE",), ("FALSE",)), names, proofs):
            body = []
            for left, side in ((True, g.lhs), (False, g.rhs)):
                context = _replace_all(side, test, _HOLE)
                if context != side:
                    body += self.rewrite(side, _replace_all(side, test, value), context, "B", name, left)
            body += proof
            lines += [("· " if i == 0 else "  ") + line for i, line in enumerate(body)]
        return lines

    # Rewriting

    @staticmethod
    def at(lhs: Term, rhs: Term, pos: int) -> Term:
        width = size(lhs)
        try:
            return subterm_at(lhs, pos) if pos < width else subterm_at(rhs, pos - width)
        except IndexError:
            raise RenderError(f"position {pos} is outside the equation") from None

    @staticmethod
    def rewrite(old: Term, new: Term, context: Term, ty: str, proof: str, left: bool) -> list[str]:
        """Rewrites one side of the target. The equation is cleared after use: see D3 in DEVIATIONS.md."""
        return [
            f"have e1 : {_equation(old, new)} := congrArg (fun z : {_type(ty)} => {_context(context)}) {proof}",
            "refine Eq.trans e1 ?_" if left else "refine Eq.trans ?_ e1.symm",
            "clear e1",
        ]

    @staticmethod
    def haves(kids: Sequence[Goal], proofs: Sequence[list[str]]) -> list[str]:
        """Proves `q1`, `q2`, ... Each proof starts without the earlier ones: see D3 in DEVIATIONS.md."""
        lines = []
        for i, (kid, proof) in enumerate(zip(kids, proofs), 1):
            earlier = [f"clear {' '.join(f'q{j}' for j in range(1, i))}"] if i > 1 else []
            lines += [f"have q{i} : {_equation(kid.lhs, kid.rhs)} := by", *_indent([*earlier, *proof])]
        return lines

    def one_rewrite(
        self, g: Goal, a: Action, premises: int, result: tuple[Term, Term] | None
    ) -> tuple[list[str], tuple[Term, Term]]:
        """Lines of one rewrite and the new sides of the rewritten equation.

        `result` holds these sides if they are known; otherwise they are computed from the rule.
        """
        if a.place == "g":
            lhs, rhs = g.lhs, g.rhs
        else:
            found = [r for r in g.hyps if r.name == a.place]
            if not found:
                raise RenderError(f"rewrite in {a.place!r}, which is not a hypothesis")
            lhs, rhs = found[0].lhs, found[0].rhs
        redex = self.at(lhs, rhs, a.pos)
        width = size(lhs)
        left = a.pos < width
        side, pos = (lhs, a.pos) if left else (rhs, a.pos - width)
        if result is None:
            side_new = replace_at(side, pos, self.contractum(a))
            result = (side_new, rhs) if left else (lhs, side_new)
        words = [ident(a.src), *map(to_lean, a.args), *(f"q{i}" for i in range(1, premises + 1))]
        proof = f"({' '.join(words)})" if len(words) > 1 else words[0]
        proof += ".symm" if a.rev else ""
        ty = type_of(redex, dict(g.vars), self.funs)
        lines = self.rewrite(side, result[0 if left else 1], replace_at(side, pos, _HOLE), ty, proof, left)
        if a.place != "g":
            name = ident(a.place)
            term = f"e1.symm.trans {name}" if left else f"{name}.trans e1"
            lines[1] = f"replace {name} : {_equation(*result)} := {term}"
        return lines, result

    def contractum(self, a: Action) -> Term:
        rule = self.rules.get(a.src)
        if rule is None:
            raise RenderError(f"{a.src!r} is not a defining equation")
        names = [b[1] for b in rule.binders]
        if len(names) != len(a.args):
            raise RenderError(f"{a.src} takes {len(names)} arguments, found {len(a.args)}")
        return substitute(rule.lhs if a.rev else rule.rhs, dict(zip(names, a.args)))

    def rw(self, g: Goal, a: Action, kids: Sequence[Goal], proofs: Sequence[list[str]]) -> list[str]:
        if not kids:
            raise RenderError("a rewrite without its main subgoal")
        lines = self.haves(kids[:-1], proofs)
        main = kids[-1]
        if a.place == "g":
            result = (main.lhs, main.rhs)
        else:
            sides = [(r.lhs, r.rhs) for r in main.hyps if r.name == a.place]
            if not sides:
                raise RenderError(f"{a.place!r} is missing after the rewrite")
            result = sides[0]
        rewriting, _ = self.one_rewrite(g, a, len(kids) - 1, result)
        lines += rewriting
        if len(kids) > 1:
            lines.append(f"clear {' '.join(f'q{i}' for i in range(1, len(kids)))}")
        return lines + proofs[-1]

    def norm(self, g: Goal, a: Action, kids: Sequence[Goal], proofs: Sequence[list[str]]) -> list[str]:
        if len(kids) != 1:
            raise RenderError(f"norm with {len(kids)} subgoals")
        lines = []
        for step in a.steps:
            rewriting, sides = self.one_rewrite(g, step, 0, None)
            lines += rewriting
            if step.place == "g":
                g = Goal(g.vars, g.hyps, g.ihs, *sides)
            else:
                hyps = tuple(Rule(r.name, r.kind, r.binders, *sides) if r.name == step.place else r for r in g.hyps)
                g = Goal(g.vars, hyps, g.ihs, g.lhs, g.rhs)
        if (g.lhs, g.rhs) != (kids[0].lhs, kids[0].rhs):
            raise RenderError("the steps of norm do not lead to its subgoal")
        return lines + proofs[0]

    # Congruence of constructors

    def cong(self, g: Goal, a: Action, kids: Sequence[Goal], proofs: Sequence[list[str]]) -> list[str]:
        head = g.lhs[0]
        if head != g.rhs[0] or not is_constructor(g.lhs):
            raise RenderError("cong on sides that do not start with the same constructor")
        places = [i for i in range(1, len(g.lhs)) if g.lhs[i] != g.rhs[i]]
        if not places or [(g.lhs[i], g.rhs[i]) for i in places] != [(k.lhs, k.rhs) for k in kids]:
            raise RenderError("the subgoals of cong are not the differing arguments")
        links = []
        current = g.lhs
        for n, i in enumerate(places, 1):
            context = (*current[:i], _HOLE, *current[i + 1 :])
            ty = CONSTRUCTORS[head][1][i - 1]
            links.append(f"(congrArg (fun z : {_type(ty)} => {_context(context)}) q{n})")
            current = (*current[:i], g.rhs[i], *current[i + 1 :])
        chain = links[0]
        for link in links[1:]:
            chain = f"({chain}.trans {link})"
        return [*self.haves(kids, proofs), f"exact {chain}"]


def render_body(t: Theorem, tree: ProofTree, theory: Theory) -> str:
    """Tactic text of the proof, starting with `intro`. This is the form that `Lemma.proof` holds."""
    g = tree.goal
    if g != initial_goal(t)[0]:
        raise RenderError(f"the root of the proof is not the statement of {t.id}")
    names = [ident(x) for x, _ in g.vars] + [ident(r.name) for r in g.hyps]
    lines = _Renderer(theory).tree(tree)
    if names:
        lines.insert(0, f"intro {' '.join(names)}")
    return "\n".join(lines) + "\n"


def render_proof(t: Theorem, tree: ProofTree, theory: Theory) -> str:
    """Complete Lean theorem whose type is the `Stmt` constant of `t`."""
    body = render_body(t, tree, theory).rstrip("\n").split("\n")
    # `intro` unfolds `Stmt`. Without variables and hypotheses there is no `intro`, but the first `show` unfolds it.
    return "\n".join([f"theorem {proof_name(t)} : {statement_name(t)} := by", *_indent(body), ""])


def check_script(t: Theorem, script: str) -> None:
    """Raises unless `script` is one theorem, stated as `render_proof` states it, with a body of known words.

    Lean runs code while it elaborates a file. No word of this list starts a command, sets an option, or gives a
    script access to files and processes, so a script that passes can do nothing but prove its theorem or fail.
    """
    head = f"theorem {proof_name(t)} : {statement_name(t)} := by\n"
    text = script.removeprefix(_SCRIPT_OPTION)
    if not text.startswith(head):
        raise RenderError(f"the script does not start with {head.strip()!r}")
    body = text.removeprefix(head)
    if not body.strip():
        raise RenderError("the script has no proof")
    for line in body.rstrip("\n").split("\n"):
        if not line.startswith("  "):
            raise RenderError(f"a line is not indented: {line[:40]!r}")
    end = 0
    while end < len(body):
        token = _SCRIPT_TOKEN.match(body, end)
        if token is None:
            raise RenderError(f"illegal text in a script: {body[end : end + 40]!r}")
        word, end = token.group(), token.end()
        if word in _PROOF_WORDS or word in _AUTOMATION_WORDS or not (word[0].isalnum() or word[0] == "_"):
            continue
        if not all(part in _PROOF_WORDS or _LOCAL_NAME.fullmatch(part) for part in word.split(".")):
            raise RenderError(f"word {word!r} in a script")


STEP_NAME = "s0_1"


def render_step(g: Goal, a: Action, out: Outcome, theory: Theory) -> str:
    """Lean theorem that states `g` with the open goals of `out` as extra hypotheses, proved by the single step `a`.

    The name is `<theory>.s0_1`. Subgoals that `out` reports as closed are proved by their closer.
    """
    renderer = _Renderer(theory)
    assumed, proofs = [], []
    for kid, closer in zip(out.kids, out.done, strict=True):
        lines = [f"show {_equation(kid.lhs, kid.rhs)}"]
        if closer is not None:
            lines.append(renderer.closer(kid, closer))
        else:
            name = f"s{len(assumed) + 1}"
            assumed.append((name, _goal_statement(kid)))
            facts = [ident(x) for x, _ in kid.vars] + [ident(r.name) for r in (*kid.hyps, *kid.ihs)]
            lines.append(f"exact {' '.join((name, *facts))}")
        proofs.append(lines)
    statement = _goal_statement(g, [text for _, text in assumed])
    names = [ident(x) for x, _ in g.vars] + [n for n, _ in assumed] + [ident(r.name) for r in (*g.hyps, *g.ihs)]
    lines = [f"intro {' '.join(names)}"] if names else []
    lines += [f"show {_equation(g.lhs, g.rhs)}", *renderer.step(g, a, out.kids, proofs)]
    if not re.fullmatch(r"T[0-9]+", theory.id):
        raise RenderError(f"illegal theory name {theory.id!r}")
    return "\n".join([f"theorem {theory.id}.{STEP_NAME} : {statement} := by", *_indent(lines), ""])
