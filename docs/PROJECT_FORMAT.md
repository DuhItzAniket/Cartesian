# Project files and palettes

The application saves a project as a text file with the ending `.cartesian` and own colours as a text file with the ending `.palette`. Both can be read, compared and changed with any editor. This page describes version 1 of both formats. The code is in `app/src/project/format.ts`, `app/src/appearance/palette-file.ts` and `app/src/files/lines.ts`; the tests read the two examples below.

## 1. Common form

- UTF-8, one entry per line. Line ends of all systems are accepted; the application writes a line feed.
- The first line names the kind of file and the version of the format: `cartesian-project 1` or `cartesian-palette 1`.
- `key = value`. The first equals sign ends the key; the value may contain others, as in `formula = y = x`. Spaces at both ends of a value do not count.
- `[heading]` starts a part. Entries before the first heading belong to the whole file.
- Empty lines and lines that start with `#` are skipped. They are not kept when the file is saved again.
- Numbers are written as in JavaScript, with a point and as many digits as are needed to get the same double-precision number back: `0.1`, `-4`, `1e-7`.

## 2. Project

```text
cartesian-project 1
title = Elliptic curve and circle
application = 0.8.0-trial.1
engine = 0.1.0

[view]
x = -5 to 5
y = -4.875 to 4.875
grid = off
tiles = selected

[equation 1]
formula = y^2 = x^3 + a*x + b
colour = 1
line = 3
shown = yes
method = interval
depth = auto

[equation 2]
formula = (x^2 + y^2 - 9)^2 = 0
colour = 2
line = auto
shown = yes
method = interval
depth = auto

[parameter a]
value = -4
range = -10 to 10

[parameter b]
value = 1
range = -10 to 10
```

| Part | Key | Value | If it is missing or wrong |
|---|---|---|---|
| whole file | `title` | up to 120 characters | `Untitled` |
| | `application`, `engine` | versions that wrote the file; `engine` is the one that computed the plots | shown as unknown |
| `[view]` | `x`, `y` | `LOW to HIGH` | the first view of the application |
| | `grid` | `on`, `off` | `off` |
| | `tiles` | whose empty tiles are shown: `selected` for the selected equation, the number of one that the user has chosen, or `off`. In a file with one equation a number means `selected`, because versions before that word always wrote a number | `selected` |
| `[equation N]`, one to six | `formula` | up to 1,000 characters, as typed; the notation is described in [METHODS.md](METHODS.md) | the equation is left out |
| | `colour` | 1 to 6, a colour of the palette | the first free one |
| | `line` | width in pixels: 1, 2, 3, 4 or 6; `auto` for the width of the settings | `auto` |
| | `shown` | `yes`, `no` | `yes` |
| | `method` | `interval`, `affine` | `interval` |
| | `depth` | 4 to 12, halvings of the view per axis; `auto` for cells narrower than a pixel of the screen | `auto` |
| `[parameter NAME]` | `value` | a number | 1 |
| | `range` | `LOW to HIGH`, the ends of the slider | -10 to 10 |

- Equations are numbered by their order in the file.
- Tiles never belong to an equation that is not shown: if the chosen or the selected one is hidden, they belong to a shown one until it is back. Files written before 28 December 2026 always hold a number or `off`; versions of the application before that date skip `selected` with a note and take the first equation.
- The two ends of a range must have a distance that double precision can hold; -1e308 to 1e308 is refused.
- A view with other proportions than the window is shown completely, with more on two sides. The ranges in the file are what the plot showed when it was saved, so a file that is opened on the same screen gives the same cells. For the same cells on every screen, write a number for `depth`.
- The results are not saved. They are computed again from the file, with method, depth and version as stated.
- A formula that cannot be read is kept and shown with its error.

## 3. Palette

A palette changes single colours of a ready one, for light and dark separately.

```text
cartesian-palette 1
name = Lecture hall
base = standard

[light]
paper = #ffffff
curve1 = #0b3d91

[dark]
curve1 = #7fb2ff
```

- `base` is `standard`, `contrast`, `colourblind` or `grey`.
- Colours are written `#rrggbb`. The names are `paper`, `panel`, `raised`, `sunk`, `mark`, `line`, `edge`, `ink`, `ink2`, `ink3`, `enclosed`, `pos`, `neg`, `tile`, `bad`, `bad-ground`, `grid`, `axis` and `curve1` to `curve6`. `pos` and `neg` are the tiles with F > 0 and F < 0.

## 4. Foreign and damaged files

- A file with another first line, a file of version 0 or of a later version, a project without any equation and a palette without any colour are refused with a reason.
- Anything else that makes no sense is skipped. The application names the lines and opens the rest.
- Unknown keys and parts are skipped as well and are lost when the file is saved again.
- Files of more than one million characters are refused.
- Opening a file only computes plots. A file cannot start a program, name another file or cause a connection.

## 5. Versions

A change that older applications would misunderstand gets a new number in the first line. New applications read all earlier versions. Entries that older applications can skip without harm may be added without a new number.
