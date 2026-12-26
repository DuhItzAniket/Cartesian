"""Port of 70 problems from TIP, "Tons of Inductive Problems", as evaluation theories.

Source: https://github.com/tip-org/benchmarks, commit bace5b2f0e45d526ec82ce5de6b25fe024984161, files
`benchmarks/isaplanner/prop_01.smt2` to `prop_86.smt2`; the definitions are quoted from
`original/isaplanner/Definitions.hs` of the same commit, from which those files were generated. The problems are
those of M. Johansson, L. Dixon and A. Bundy, "Case-Analysis for Rippling and Inductive Proof", ITP 2010.

The quoted problems and definitions are covered by this notice; the full text is in `benchmarks/prover_v1/TIP_LICENSE`:

    Copyright (c) 2015-2016, Dan Rosén and contributors. All rights reserved.
    Redistribution and use in source and binary forms, with or without modification, are permitted under the
    conditions of the 3-clause BSD license.

What the port changes:

- Lists and trees hold Nat instead of elements of an arbitrary type.
- A Boolean goal or condition `b` becomes `b = true`, and `not b` becomes `b = false`. The condition "not empty"
  (48, 60, 62) becomes `isNil xs = false`.
- Overlapping equations are split so that each holds on its own, for example `max x Z = x` into the equation for `Z` and
  the one for `S x`. `case b of True -> x; _ -> y` becomes `cond b x y`, and `b && c` becomes `cond b c false`, which is
  its definition in the SMT-LIB files.
- 16 problems are left out: `NOT_PORTED` gives the reasons. Results are reported out of 70 and out of 86.

Each problem becomes a theory of its own with the functions that it needs.
"""

from __future__ import annotations

from typing import NamedTuple

from .terms import FunDef, Term, Theorem, Theory, parse

# The theory of problem 7 is `T900007`. Generated theories have smaller numbers.
THEORY_BASE = 900_000

TOTAL = 86
_HIGHER_ORDER = "a function is an argument"
_PAIRS = "zip needs pairs"
NOT_PORTED = dict.fromkeys((12, 14, 35, 36, 41, 43, 66, 73), _HIGHER_ORDER) | dict.fromkeys(
    (44, 45, 46, 58, 82, 83, 84, 85), _PAIRS
)


class Function(NamedTuple):
    """`source` is the Haskell text. The port follows as argument types, result type, recursive argument, equations.

    Terms are written as on the wire, with the names of the source instead of `f0`, `f1`, ....
    """

    source: str
    args: str
    ret: str
    rec_arg: int
    equations: tuple[tuple[str, str], ...]


class Problem(NamedTuple):
    """`source` is the text of the `prove` command without line breaks.

    The port follows as variables, condition, left side and right side.
    """

    source: str
    variables: str
    condition: str
    lhs: str
    rhs: str


# Every function comes after the functions that it calls.
FUNCTIONS: dict[str, Function] = {
    "isNil": Function(
        """\
null [] = True
null _  = False""",
        "L", "B", 0,
        (
            ("isNil NIL", "TRUE"),
            ("isNil CONS p0 p1", "FALSE"),
        ),
    ),
    "eq": Function(
        """\
Z     == Z     = True
Z     == _     = False
(S _) == Z     = False
(S x) == (S y) = x == y""",
        "NN", "B", 0,
        (
            ("eq Z Z", "TRUE"),
            ("eq Z S p0", "FALSE"),
            ("eq S p0 Z", "FALSE"),
            ("eq S p0 S p1", "eq p0 p1"),
        ),
    ),
    "le": Function(
        """\
Z     <= _     = True
_     <= Z     = False
(S x) <= (S y) = x <= y""",
        "NN", "B", 0,
        (
            ("le Z p0", "TRUE"),
            ("le S p0 Z", "FALSE"),
            ("le S p0 S p1", "le p0 p1"),
        ),
    ),
    "lt": Function(
        """\
_     < Z     = False
Z     < _     = True
(S x) < (S y) = x < y""",
        "NN", "B", 1,
        (
            ("lt p0 Z", "FALSE"),
            ("lt Z S p0", "TRUE"),
            ("lt S p0 S p1", "lt p0 p1"),
        ),
    ),
    "add": Function(
        """\
Z     + y = y
(S x) + y = S (x + y)""",
        "NN", "N", 0,
        (
            ("add Z p0", "p0"),
            ("add S p0 p1", "S add p0 p1"),
        ),
    ),
    "sub": Function(
        """\
Z     - _     = Z
x     - Z     = x
(S x) - (S y) = x - y""",
        "NN", "N", 0,
        (
            ("sub Z p0", "Z"),
            ("sub S p0 Z", "S p0"),
            ("sub S p0 S p1", "sub p0 p1"),
        ),
    ),
    "min": Function(
        """\
min Z     y     = Z
min (S x) Z     = Z
min (S x) (S y) = S (min x y)""",
        "NN", "N", 0,
        (
            ("min Z p0", "Z"),
            ("min S p0 Z", "Z"),
            ("min S p0 S p1", "S min p0 p1"),
        ),
    ),
    "max": Function(
        """\
max Z     y     = y             --
max x     Z     = x
max (S x) (S y) = S (max x y)""",
        "NN", "N", 0,
        (
            ("max Z p0", "p0"),
            ("max S p0 Z", "S p0"),
            ("max S p0 S p1", "S max p0 p1"),
        ),
    ),
    "app": Function(
        """\
[] ++ ys = ys
(x:xs) ++ ys = x : (xs ++ ys)""",
        "LL", "L", 0,
        (
            ("app NIL p0", "p0"),
            ("app CONS p0 p1 p2", "CONS p0 app p1 p2"),
        ),
    ),
    "rev": Function(
        """\
rev [] = []
rev (x:xs) = rev xs ++ [x]""",
        "L", "L", 0,
        (
            ("rev NIL", "NIL"),
            ("rev CONS p0 p1", "app rev p1 CONS p0 NIL"),
        ),
    ),
    "delete": Function(
        """\
delete _ [] = []
delete n (x:xs) =
  case n == x of
    True -> delete n xs
    False -> x : (delete n xs)""",
        "NL", "L", 1,
        (
            ("delete p0 NIL", "NIL"),
            ("delete p0 CONS p1 p2", "SEL eq p0 p1 delete p0 p2 CONS p1 delete p0 p2"),
        ),
    ),
    "len": Function(
        """\
len [] = Z
len (_:xs) = S (len xs)""",
        "L", "N", 0,
        (
            ("len NIL", "Z"),
            ("len CONS p0 p1", "S len p1"),
        ),
    ),
    "elem": Function(
        """\
elem _ [] = False
elem n (x:xs) =
  case n == x of
    True -> True
    False -> elem n xs""",
        "NL", "B", 1,
        (
            ("elem p0 NIL", "FALSE"),
            ("elem p0 CONS p1 p2", "SEL eq p0 p1 TRUE elem p0 p2"),
        ),
    ),
    "drop": Function(
        """\
drop Z xs = xs
drop _ [] = []
drop (S x) (_:xs) = drop x xs""",
        "NL", "L", 0,
        (
            ("drop Z p0", "p0"),
            ("drop S p0 NIL", "NIL"),
            ("drop S p0 CONS p1 p2", "drop p0 p2"),
        ),
    ),
    "take": Function(
        """\
take Z _ = []
take _ [] = []
take (S x) (y:ys) = y : (take x ys)""",
        "NL", "L", 0,
        (
            ("take Z p0", "NIL"),
            ("take S p0 NIL", "NIL"),
            ("take S p0 CONS p1 p2", "CONS p1 take p0 p2"),
        ),
    ),
    "count": Function(
        """\
count x [] = Z
count x (y:ys) =
  case x == y of
    True -> S (count x ys)
    _ -> count x ys""",
        "NL", "N", 1,
        (
            ("count p0 NIL", "Z"),
            ("count p0 CONS p1 p2", "SEL eq p0 p1 S count p0 p2 count p0 p2"),
        ),
    ),
    "butlast": Function(
        """\
butlast [] = []
butlast [x] = []
butlast (x:xs) = x:(butlast xs)""",
        "L", "L", 0,
        (
            ("butlast NIL", "NIL"),
            ("butlast CONS p0 NIL", "NIL"),
            ("butlast CONS p0 CONS p1 p2", "CONS p0 butlast CONS p1 p2"),
        ),
    ),
    "last": Function(
        """\
last [] = Z
last [x] = x
last (x:xs) = last xs""",
        "L", "N", 0,
        (
            ("last NIL", "Z"),
            ("last CONS p0 NIL", "p0"),
            ("last CONS p0 CONS p1 p2", "last CONS p1 p2"),
        ),
    ),
    "sorted": Function(
        """\
sorted [] = True
sorted [x] = True
sorted (x:y:ys) = (x <= y) && sorted (y:ys)""",
        "L", "B", 0,
        (
            ("sorted NIL", "TRUE"),
            ("sorted CONS p0 NIL", "TRUE"),
            ("sorted CONS p0 CONS p1 p2", "SEL le p0 p1 sorted CONS p1 p2 FALSE"),
        ),
    ),
    "insort": Function(
        """\
insort n [] = [n]
insort n (x:xs) =
  case n <= x of
    True -> n : x : xs
    _ -> x : (insort n xs)""",
        "NL", "L", 1,
        (
            ("insort p0 NIL", "CONS p0 NIL"),
            ("insort p0 CONS p1 p2", "SEL le p0 p1 CONS p0 CONS p1 p2 CONS p1 insort p0 p2"),
        ),
    ),
    "ins": Function(
        """\
ins n [] = [n]
ins n (x:xs) =
  case n < x of
    True -> n : x : xs
    _ -> x : (ins n xs)""",
        "NL", "L", 1,
        (
            ("ins p0 NIL", "CONS p0 NIL"),
            ("ins p0 CONS p1 p2", "SEL lt p0 p1 CONS p0 CONS p1 p2 CONS p1 ins p0 p2"),
        ),
    ),
    "ins1": Function(
        """\
ins1 n [] = [n]
ins1 n (x:xs) =
  case n == x of
    True -> x : xs
    _ -> x : (ins1 n xs)""",
        "NL", "L", 1,
        (
            ("ins1 p0 NIL", "CONS p0 NIL"),
            ("ins1 p0 CONS p1 p2", "SEL eq p0 p1 CONS p1 p2 CONS p1 ins1 p0 p2"),
        ),
    ),
    "sort": Function(
        """\
sort [] = []
sort (x:xs) = insort x (sort xs)""",
        "L", "L", 0,
        (
            ("sort NIL", "NIL"),
            ("sort CONS p0 p1", "insort p0 sort p1"),
        ),
    ),
    "butlastConcat": Function(
        """\
butlastConcat xs [] = butlast xs
butlastConcat xs ys = xs ++ butlast ys""",
        "LL", "L", 1,
        (
            ("butlastConcat p0 NIL", "butlast p0"),
            ("butlastConcat p0 CONS p1 p2", "app p0 butlast CONS p1 p2"),
        ),
    ),
    "lastOfTwo": Function(
        """\
lastOfTwo xs [] = last xs
lastOfTwo _ ys = last ys""",
        "LL", "N", 1,
        (
            ("lastOfTwo p0 NIL", "last p0"),
            ("lastOfTwo p0 CONS p1 p2", "last CONS p1 p2"),
        ),
    ),
    "height": Function(
        """\
height Leaf = Z
height (Node l x r) = S (max (height l) (height r))""",
        "T", "N", 0,
        (
            ("height LEAF", "Z"),
            ("height NODE p0 p1 p2", "S max height p0 height p2"),
        ),
    ),
    "mirror": Function(
        """\
mirror Leaf = Leaf
mirror (Node l x r) = Node (mirror r) x (mirror l)""",
        "T", "T", 0,
        (
            ("mirror LEAF", "LEAF"),
            ("mirror NODE p0 p1 p2", "NODE mirror p2 p1 mirror p0"),
        ),
    ),
}  # fmt: skip


PROBLEMS: dict[int, Problem] = {
    1: Problem(
        "(par (a) (forall ((n Nat) (xs (list a))) (= (++ (take n xs) (drop n xs)) xs)))",
        "n:N xs:L", "", "app take n xs drop n xs", "xs",
    ),
    2: Problem(
        "(forall ((n Nat) (xs (list Nat)) (ys (list Nat))) (= (+2 (count n xs) (count n ys)) (count n (++ xs "
        "ys))))",
        "n:N xs:L ys:L", "", "add count n xs count n ys", "count n app xs ys",
    ),
    3: Problem(
        "(forall ((n Nat) (xs (list Nat)) (ys (list Nat))) (<=2 (count n xs) (count n (++ xs ys))))",
        "n:N xs:L ys:L", "", "le count n xs count n app xs ys", "TRUE",
    ),
    4: Problem(
        "(forall ((n Nat) (xs (list Nat))) (= (S (count n xs)) (count n (cons n xs))))",
        "n:N xs:L", "", "S count n xs", "count n CONS n xs",
    ),
    5: Problem(
        "(forall ((n Nat) (x Nat) (xs (list Nat))) (=> (= n x) (= (S (count n xs)) (count n (cons x xs)))))",
        "n:N x:N xs:L", "n = x", "S count n xs", "count n CONS x xs",
    ),
    6: Problem(
        "(forall ((n Nat) (m Nat)) (= (|-2| n (+2 n m)) Z))",
        "n:N m:N", "", "sub n add n m", "Z",
    ),
    7: Problem(
        "(forall ((n Nat) (m Nat)) (= (|-2| (+2 n m) n) m))",
        "n:N m:N", "", "sub add n m n", "m",
    ),
    8: Problem(
        "(forall ((k Nat) (m Nat) (n Nat)) (= (|-2| (+2 k m) (+2 k n)) (|-2| m n)))",
        "k:N m:N n:N", "", "sub add k m add k n", "sub m n",
    ),
    9: Problem(
        "(forall ((i Nat) (j Nat) (k Nat)) (= (|-2| (|-2| i j) k) (|-2| i (+2 j k))))",
        "i:N j:N k:N", "", "sub sub i j k", "sub i add j k",
    ),
    10: Problem(
        "(forall ((m Nat)) (= (|-2| m m) Z))",
        "m:N", "", "sub m m", "Z",
    ),
    11: Problem(
        "(par (a) (forall ((xs (list a))) (= (drop Z xs) xs)))",
        "xs:L", "", "drop Z xs", "xs",
    ),
    13: Problem(
        "(par (a) (forall ((n Nat) (x a) (xs (list a))) (= (drop (S n) (cons x xs)) (drop n xs))))",
        "n:N x:N xs:L", "", "drop S n CONS x xs", "drop n xs",
    ),
    15: Problem(
        "(forall ((x Nat) (xs (list Nat))) (= (len (ins x xs)) (S (len xs))))",
        "x:N xs:L", "", "len ins x xs", "S len xs",
    ),
    16: Problem(
        "(forall ((x Nat) (xs (list Nat))) (=> (= xs (_ nil Nat)) (= (last (cons x xs)) x)))",
        "x:N xs:L", "xs = NIL", "last CONS x xs", "x",
    ),
    17: Problem(
        "(forall ((n Nat)) (= (<=2 n Z) (== n Z)))",
        "n:N", "", "le n Z", "eq n Z",
    ),
    18: Problem(
        "(forall ((i Nat) (m Nat)) (<2 i (S (+2 i m))))",
        "i:N m:N", "", "lt i S add i m", "TRUE",
    ),
    19: Problem(
        "(par (a) (forall ((n Nat) (xs (list a))) (= (len (drop n xs)) (|-2| (len xs) n))))",
        "n:N xs:L", "", "len drop n xs", "sub len xs n",
    ),
    20: Problem(
        "(forall ((xs (list Nat))) (= (len (sort xs)) (len xs)))",
        "xs:L", "", "len sort xs", "len xs",
    ),
    21: Problem(
        "(forall ((n Nat) (m Nat)) (<=2 n (+2 n m)))",
        "n:N m:N", "", "le n add n m", "TRUE",
    ),
    22: Problem(
        "(forall ((a Nat) (b Nat) (c Nat)) (= (max (max a b) c) (max a (max b c))))",
        "a:N b:N c:N", "", "max max a b c", "max a max b c",
    ),
    23: Problem(
        "(forall ((a Nat) (b Nat)) (= (max a b) (max b a)))",
        "a:N b:N", "", "max a b", "max b a",
    ),
    24: Problem(
        "(forall ((a Nat) (b Nat)) (= (== (max a b) a) (<=2 b a)))",
        "a:N b:N", "", "eq max a b a", "le b a",
    ),
    25: Problem(
        "(forall ((a Nat) (b Nat)) (= (== (max a b) b) (<=2 a b)))",
        "a:N b:N", "", "eq max a b b", "le a b",
    ),
    26: Problem(
        "(forall ((x Nat) (xs (list Nat)) (ys (list Nat))) (=> (elem x xs) (elem x (++ xs ys))))",
        "x:N xs:L ys:L", "elem x xs = TRUE", "elem x app xs ys", "TRUE",
    ),
    27: Problem(
        "(forall ((x Nat) (xs (list Nat)) (ys (list Nat))) (=> (elem x ys) (elem x (++ xs ys))))",
        "x:N xs:L ys:L", "elem x ys = TRUE", "elem x app xs ys", "TRUE",
    ),
    28: Problem(
        "(forall ((x Nat) (xs (list Nat))) (elem x (++ xs (cons x (_ nil Nat)))))",
        "x:N xs:L", "", "elem x app xs CONS x NIL", "TRUE",
    ),
    29: Problem(
        "(forall ((x Nat) (xs (list Nat))) (elem x (ins1 x xs)))",
        "x:N xs:L", "", "elem x ins1 x xs", "TRUE",
    ),
    30: Problem(
        "(forall ((x Nat) (xs (list Nat))) (elem x (ins x xs)))",
        "x:N xs:L", "", "elem x ins x xs", "TRUE",
    ),
    31: Problem(
        "(forall ((a Nat) (b Nat) (c Nat)) (= (min (min a b) c) (min a (min b c))))",
        "a:N b:N c:N", "", "min min a b c", "min a min b c",
    ),
    32: Problem(
        "(forall ((a Nat) (b Nat)) (= (min a b) (min b a)))",
        "a:N b:N", "", "min a b", "min b a",
    ),
    33: Problem(
        "(forall ((a Nat) (b Nat)) (= (== (min a b) a) (<=2 a b)))",
        "a:N b:N", "", "eq min a b a", "le a b",
    ),
    34: Problem(
        "(forall ((a Nat) (b Nat)) (= (== (min a b) b) (<=2 b a)))",
        "a:N b:N", "", "eq min a b b", "le b a",
    ),
    37: Problem(
        "(forall ((x Nat) (xs (list Nat))) (not (elem x (delete x xs))))",
        "x:N xs:L", "", "elem x delete x xs", "FALSE",
    ),
    38: Problem(
        "(forall ((n Nat) (xs (list Nat))) (= (count n (++ xs (cons n (_ nil Nat)))) (S (count n xs))))",
        "n:N xs:L", "", "count n app xs CONS n NIL", "S count n xs",
    ),
    39: Problem(
        "(forall ((n Nat) (x Nat) (xs (list Nat))) (= (+2 (count n (cons x (_ nil Nat))) (count n xs)) (count "
        "n (cons x xs))))",
        "n:N x:N xs:L", "", "add count n CONS x NIL count n xs", "count n CONS x xs",
    ),
    40: Problem(
        "(par (a) (forall ((xs (list a))) (= (take Z xs) (_ nil a))))",
        "xs:L", "", "take Z xs", "NIL",
    ),
    42: Problem(
        "(par (a) (forall ((n Nat) (x a) (xs (list a))) (= (take (S n) (cons x xs)) (cons x (take n xs)))))",
        "n:N x:N xs:L", "", "take S n CONS x xs", "CONS x take n xs",
    ),
    47: Problem(
        "(par (a) (forall ((a1 (Tree a))) (= (height (mirror a1)) (height a1))))",
        "a1:T", "", "height mirror a1", "height a1",
    ),
    48: Problem(
        "(forall ((xs (list Nat))) (=> (not (match xs ((nil true) ((cons x y) false)))) (= (++ (butlast xs) "
        "(cons (last xs) (_ nil Nat))) xs)))",
        "xs:L", "isNil xs = FALSE", "app butlast xs CONS last xs NIL", "xs",
    ),
    49: Problem(
        "(par (a) (forall ((xs (list a)) (ys (list a))) (= (butlast (++ xs ys)) (butlastConcat xs ys))))",
        "xs:L ys:L", "", "butlast app xs ys", "butlastConcat xs ys",
    ),
    50: Problem(
        "(par (a) (forall ((xs (list a))) (= (butlast xs) (take (|-2| (len xs) (S Z)) xs))))",
        "xs:L", "", "butlast xs", "take sub len xs S Z xs",
    ),
    51: Problem(
        "(par (a) (forall ((xs (list a)) (x a)) (= (butlast (++ xs (cons x (_ nil a)))) xs)))",
        "xs:L x:N", "", "butlast app xs CONS x NIL", "xs",
    ),
    52: Problem(
        "(forall ((n Nat) (xs (list Nat))) (= (count n xs) (count n (rev xs))))",
        "n:N xs:L", "", "count n xs", "count n rev xs",
    ),
    53: Problem(
        "(forall ((n Nat) (xs (list Nat))) (= (count n xs) (count n (sort xs))))",
        "n:N xs:L", "", "count n xs", "count n sort xs",
    ),
    54: Problem(
        "(forall ((n Nat) (m Nat)) (= (|-2| (+2 m n) n) m))",
        "n:N m:N", "", "sub add m n n", "m",
    ),
    55: Problem(
        "(par (a) (forall ((n Nat) (xs (list a)) (ys (list a))) (= (drop n (++ xs ys)) (++ (drop n xs) (drop "
        "(|-2| n (len xs)) ys)))))",
        "n:N xs:L ys:L", "", "drop n app xs ys", "app drop n xs drop sub n len xs ys",
    ),
    56: Problem(
        "(par (a) (forall ((n Nat) (m Nat) (xs (list a))) (= (drop n (drop m xs)) (drop (+2 n m) xs))))",
        "n:N m:N xs:L", "", "drop n drop m xs", "drop add n m xs",
    ),
    57: Problem(
        "(par (a) (forall ((n Nat) (m Nat) (xs (list a))) (= (drop n (take m xs)) (take (|-2| m n) (drop n "
        "xs)))))",
        "n:N m:N xs:L", "", "drop n take m xs", "take sub m n drop n xs",
    ),
    59: Problem(
        "(forall ((xs (list Nat)) (ys (list Nat))) (=> (= ys (_ nil Nat)) (= (last (++ xs ys)) (last xs))))",
        "xs:L ys:L", "ys = NIL", "last app xs ys", "last xs",
    ),
    60: Problem(
        "(forall ((xs (list Nat)) (ys (list Nat))) (=> (not (match ys ((nil true) ((cons x y) false)))) (= "
        "(last (++ xs ys)) (last ys))))",
        "xs:L ys:L", "isNil ys = FALSE", "last app xs ys", "last ys",
    ),
    61: Problem(
        "(forall ((xs (list Nat)) (ys (list Nat))) (= (last (++ xs ys)) (lastOfTwo xs ys)))",
        "xs:L ys:L", "", "last app xs ys", "lastOfTwo xs ys",
    ),
    62: Problem(
        "(forall ((xs (list Nat)) (x Nat)) (=> (not (match xs ((nil true) ((cons y z) false)))) (= (last "
        "(cons x xs)) (last xs))))",
        "xs:L x:N", "isNil xs = FALSE", "last CONS x xs", "last xs",
    ),
    63: Problem(
        "(forall ((n Nat) (xs (list Nat))) (=> (<2 n (len xs)) (= (last (drop n xs)) (last xs))))",
        "n:N xs:L", "lt n len xs = TRUE", "last drop n xs", "last xs",
    ),
    64: Problem(
        "(forall ((x Nat) (xs (list Nat))) (= (last (++ xs (cons x (_ nil Nat)))) x))",
        "x:N xs:L", "", "last app xs CONS x NIL", "x",
    ),
    65: Problem(
        "(forall ((i Nat) (m Nat)) (<2 i (S (+2 m i))))",
        "i:N m:N", "", "lt i S add m i", "TRUE",
    ),
    67: Problem(
        "(par (a) (forall ((xs (list a))) (= (len (butlast xs)) (|-2| (len xs) (S Z)))))",
        "xs:L", "", "len butlast xs", "sub len xs S Z",
    ),
    68: Problem(
        "(forall ((n Nat) (xs (list Nat))) (<=2 (len (delete n xs)) (len xs)))",
        "n:N xs:L", "", "le len delete n xs len xs", "TRUE",
    ),
    69: Problem(
        "(forall ((n Nat) (m Nat)) (<=2 n (+2 m n)))",
        "n:N m:N", "", "le n add m n", "TRUE",
    ),
    70: Problem(
        "(forall ((m Nat) (n Nat)) (=> (<=2 m n) (<=2 m (S n))))",
        "m:N n:N", "le m n = TRUE", "le m S n", "TRUE",
    ),
    71: Problem(
        "(forall ((x Nat) (y Nat) (xs (list Nat))) (=> (not (== x y)) (= (elem x (ins y xs)) (elem x xs))))",
        "x:N y:N xs:L", "eq x y = FALSE", "elem x ins y xs", "elem x xs",
    ),
    72: Problem(
        "(par (a) (forall ((i Nat) (xs (list a))) (= (rev (drop i xs)) (take (|-2| (len xs) i) (rev xs)))))",
        "i:N xs:L", "", "rev drop i xs", "take sub len xs i rev xs",
    ),
    74: Problem(
        "(par (a) (forall ((i Nat) (xs (list a))) (= (rev (take i xs)) (drop (|-2| (len xs) i) (rev xs)))))",
        "i:N xs:L", "", "rev take i xs", "drop sub len xs i rev xs",
    ),
    75: Problem(
        "(forall ((n Nat) (m Nat) (xs (list Nat))) (= (+2 (count n xs) (count n (cons m (_ nil Nat)))) (count "
        "n (cons m xs))))",
        "n:N m:N xs:L", "", "add count n xs count n CONS m NIL", "count n CONS m xs",
    ),
    76: Problem(
        "(forall ((n Nat) (m Nat) (xs (list Nat))) (=> (not (== n m)) (= (count n (++ xs (cons m (_ nil "
        "Nat)))) (count n xs))))",
        "n:N m:N xs:L", "eq n m = FALSE", "count n app xs CONS m NIL", "count n xs",
    ),
    77: Problem(
        "(forall ((x Nat) (xs (list Nat))) (=> (sorted xs) (sorted (insort x xs))))",
        "x:N xs:L", "sorted xs = TRUE", "sorted insort x xs", "TRUE",
    ),
    78: Problem(
        "(forall ((xs (list Nat))) (sorted (sort xs)))",
        "xs:L", "", "sorted sort xs", "TRUE",
    ),
    79: Problem(
        "(forall ((m Nat) (n Nat) (k Nat)) (= (|-2| (|-2| (S m) n) (S k)) (|-2| (|-2| m n) k)))",
        "m:N n:N k:N", "", "sub sub S m n S k", "sub sub m n k",
    ),
    80: Problem(
        "(par (a) (forall ((n Nat) (xs (list a)) (ys (list a))) (= (take n (++ xs ys)) (++ (take n xs) (take "
        "(|-2| n (len xs)) ys)))))",
        "n:N xs:L ys:L", "", "take n app xs ys", "app take n xs take sub n len xs ys",
    ),
    81: Problem(
        "(par (a) (forall ((n Nat) (m Nat) (xs (list a))) (= (take n (drop m xs)) (drop m (take (+2 n m) "
        "xs)))))",
        "n:N m:N xs:L", "", "take n drop m xs", "drop m take add n m xs",
    ),
    86: Problem(
        "(forall ((x Nat) (y Nat) (xs (list Nat))) (=> (<2 x y) (= (elem x (ins y xs)) (elem x xs))))",
        "x:N y:N xs:L", "lt x y = TRUE", "elem x ins y xs", "elem x xs",
    ),
}  # fmt: skip


def _called(term: str) -> set[str]:
    return {word for word in term.split() if word in FUNCTIONS}


def _needed(problem: Problem) -> list[str]:
    """Functions reachable from the problem, in the order of `FUNCTIONS`."""
    needed = _called(" ".join((problem.condition, problem.lhs, problem.rhs)))
    for name in reversed(FUNCTIONS):
        if name in needed:
            needed |= {word for _, rhs in FUNCTIONS[name].equations for word in _called(rhs)}
    return [name for name in FUNCTIONS if name in needed]


def theory(number: int) -> Theory:
    """The theory of one problem, with functions `f0`, `f1`, ... and variables `v0`, `v1`, ... in source order."""
    problem = PROBLEMS[number]
    names = _needed(problem)
    rename = {name: f"f{i}" for i, name in enumerate(names)}
    arity = {rename[name]: len(FUNCTIONS[name].args) for name in names}

    def term(text: str) -> Term:
        return parse(" ".join(rename.get(word, word) for word in text.split()), arity)

    funs = tuple(
        FunDef(
            rename[name],
            tuple(FUNCTIONS[name].args),
            FUNCTIONS[name].ret,
            FUNCTIONS[name].rec_arg,
            tuple((term(lhs), term(rhs)) for lhs, rhs in FUNCTIONS[name].equations),
        )
        for name in names
    )
    variables = []
    for i, entry in enumerate(problem.variables.split()):
        name, _, ty = entry.partition(":")
        rename[name] = f"v{i}"
        variables.append((f"v{i}", ty))
    hyp = tuple(term(side) for side in problem.condition.split(" = ")) if problem.condition else None
    name = f"T{THEORY_BASE + number}"
    theorem = Theorem(f"{name}.s1", name, tuple(variables), hyp, term(problem.lhs), term(problem.rhs), ())
    return Theory(name, funs, (), (theorem,))


def theories() -> tuple[Theory, ...]:
    """The 70 ported problems in the order of the source."""
    return tuple(theory(number) for number in PROBLEMS)
