# Project files and palettes

The application saves a project as a text file with the ending `.cartesian` and own colours as a text file with the ending `.palette`. Both can be read, compared and changed with any editor. This page describes versions 1 to 3 of projects and version 1 of palettes. The code is in `app/src/project/format.ts`, `app/src/simulate/system.ts`, `app/src/simulate/saved.ts`, `app/src/data/data.ts`, `app/src/appearance/palette-file.ts` and `app/src/files/lines.ts`; the tests read the four examples below.

## 1. Common form

- UTF-8, one entry per line. Line ends of all systems are accepted; the application writes a line feed.
- The first line names the kind of file and the version of the format: `cartesian-project 1`, `cartesian-project 2`, `cartesian-project 3` or `cartesian-palette 1`.
- `key = value`. The first equals sign ends the key; the value may contain others, as in `formula = y = x`. Spaces at both ends of a value do not count.
- `[heading]` starts a part. Entries before the first heading belong to the whole file.
- Empty lines and lines that start with `#` are skipped. They are not kept when the file is saved again.
- Numbers are written as in JavaScript, with a point and as many digits as are needed to get the same double-precision number back: `0.1`, `-4`, `1e-7`.

## 2. Project in the plane, version 1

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
| | `tiles` | whose empty tiles are shown: `selected` for the selected equation, the number of one that the user has chosen, or `off`. In a file with one equation in the plane a number means `selected`, because versions before that word always wrote a number | `selected` |
| `[equation N]`, one to six in the plane | `formula` | up to 1,000 characters, as typed; the notation is described in [METHODS.md](METHODS.md) | the equation is left out |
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

## 3. Space, version 2

A project with something in space, or with the picture in space open, has version 2. It contains everything of version 1, with the same meaning, and the parts below. A project that uses the plane only is still written as version 1, so that older applications can read it.

```text
cartesian-project 2
title = Section and cube
application = 0.8.0-trial.1
engine = 0.1.0

[view]
grid = off
tiles = selected
picture = space

[space]
x = -2.5 to 2.5
y = -2.5 to 2.5
z = -2.5 to 2.5
z-range = auto
direction = -37.5
elevation = 30
zoom = 1
shift = 0 0
projection = perspective
axes = box
scale = auto

[section]
normal = 0 0 1
offset = 1.5
hide = above
hatch = yes
colour = 2

[equation 1]
formula = x^4 + y^4 + z^4 - 5(x^2 + y^2 + z^2) + 11.8 = 0
colour = 1
line = auto
shown = yes
method = interval
depth = auto
place = space
colouring = auto
opacity = 100
lines = auto
contour-step = auto
cells = auto

[shape 2]
kind = cube
dimension = 4
size = 2
turns = 1-4 45, 2-4 35.26439, 3-4 30
planes = 1-4, 3-4
slices = 0.4
eye = 5
colour = 3
shown = yes
```

| Part | Key | Value | If it is missing or wrong |
|---|---|---|---|
| `[view]` | `picture` | `plane`, `space`: the picture that is open | `plane`, or `space` if nothing is in the plane |
| `[space]` | `x`, `y`, `z` | `LOW to HIGH`, the box in which surfaces are computed | -5 to 5 |
| | `z-range` | `auto`: the application chooses new heights when a formula changes; `fixed` | `auto` |
| | `direction`, `elevation` | degrees; the direction turns about the z axis, 0 looks along y with x to the right; elevation from -90 to 90 | -37.5 and 30 |
| | `zoom` | 0.05 to 200; 1 shows the whole box | 1 |
| | `shift` | to the right and down, in shares of the shorter side of the picture | `0 0` |
| | `projection` | `perspective`, `parallel` | `perspective` |
| | `axes` | `box`, `cross`, `none` | `box` |
| | `scale` | `true` for equal lengths on all axes, `fit` for sides of the box drawn equally long, `auto`: `true`, unless the box is more than three times as high as wide or one side is more than ten times as long as another | `auto` |
| `[section]` | `normal`, `offset` | the plane of all points with a x + b y + c z = offset, a b c being the normal | `0 0 1` and 0 |
| | `hide` | `above` (where the normal points), `below`, `nothing` | `above` |
| | `hatch` | `yes`, `no`: hatch the cut face of closed surfaces | `yes` |
| | `colour` | 1 to 6; if a surface has the same, a free one is shown | 2 |
| `[equation N]` | `place` | `space`; without it the equation belongs to the plane | the plane |
| | `colouring` | `height`, `plain`, `auto` | `auto` |
| | `opacity` | 100, 80, 60, 40 or 20 percent | 100 |
| | `lines` | `contours`, `grid`, `triangles`, `none`, `auto` | `auto` |
| | `contour-step` | distance of the contours, or `auto` | `auto` |
| | `cells` | 8 to 500 cells along the longest side of the box, or `auto` | `auto` |
| `[shape N]` | `kind` | `cube`, `simplex`, `cross`, `24-cell`, `120-cell`, `600-cell` | `cube` |
| | `dimension` | 4 to 10; the last three kinds exist in 4 only | 4 |
| | `size` | distance of the corners from the centre | 2; for a cube the length that gives edges of 2 |
| | `turns` | `A-B DEGREES`, separated by commas: turns of axis A towards axis B, one of which is the fourth or a later one; or `none`. Axes are numbered from 1. They are applied in the order 1-4, 2-4, 3-4, 1-5 and so on, whatever their order in the file | `none` |
| | `planes` | the planes in which dragging and playing turn, or `none` | the first and the last axis |
| | `slices` | positions along the last axis, the one before it, and so on down to the fourth | 0 |
| | `eye` | distance of the eye along each hidden direction, larger than the size; 0 for a parallel projection. In *n* dimensions, more than √(n − 3) times the size sees the shape in every position; with less, some turns are refused | 2.5 √(n − 3) times the size |
| | `colour`, `shown` | as for equations | |

- Six entries fit into space, equations and shapes together, beside six equations of the plane. They are numbered together, by their order in the file.
- `tiles` names an equation of the plane, by its number in the file; the number of a surface or a shape means `selected`. In a file without an equation in the plane `off` means `selected` as well, because the first versions with space always wrote `off` there.
- For an equation in space, `line`, `method` and `depth` have no effect. They are kept for the case that it returns to the plane.
- The positions of a section and of slices, the angles and the box are exact numbers. Surfaces, sections and measured distances are not saved; they are computed again.

## 4. Simulations and data, version 3

A project with a system of differential equations, with measured pairs, or with one of their pictures open, has version 3. It contains everything of the versions before, with the same meaning, and the parts below. All other projects are still written as version 1 or 2. The lines of a system are described in [SIMULATION.md](SIMULATION.md#8-in-the-application).

```text
cartesian-project 3
title = Oscillator and air
application = 0.8.0-trial.1
engine = 0.1.0

[view]
grid = off
tiles = selected
picture = simulate

[system]
formula = x'' = -k x
formula = x(0) = 1
formula = E = x'^2/2 + k x^2/2
end = 20
rows = 2000
method = explicit
tolerance = 1e-8
absolute-tolerance = auto
longest-step = auto
across = x
upwards = x'
x = -2 to 2
y = -3 to 3

[data]
name = boyle.csv
kind = pairs
labels = volume; pressure
shown = yes
x = 20 to 50
y = 25 to 75
row = 48 29.125
row = 36 39.3125
row = 24 58.8125

[parameter k]
value = 4
range = 0 to 10

[parameter x'(0)]
value = 0
range = -10 to 10
```

| Part | Key | Value | If it is missing or wrong |
|---|---|---|---|
| `[view]` | `picture` | also `simulate` and `data` | if nothing is in the plane: `space` if something is there, else `simulate` with a system, else `data` |
| `[system]`, at most one | `formula` | one line of the system: an equation, a start value, a definition or a condition, or several with semicolons; repeated, in the order of the file, up to 16,000 characters together | the line is left out; without any line the part is skipped |
| | `end` | a number, the end of the run; the start stands in the lines | 20 |
| | `rows` | 2 to 20,000 rows of the result | 2000 |
| | `method` | `explicit`, `implicit` | `explicit` |
| | `tolerance` | 1e-11 to 1e-2, relative | 1e-8 |
| | `absolute-tolerance`, `longest-step` | a positive number, or `auto` | `auto` |
| | `across`, `upwards` | names of the columns on the axes of the picture: the time, an unknown such as `x'`, or a definition; `upwards` can have several with semicolons between them, which are shown over the time | chosen by the picture |
| | `x`, `y` | `LOW to HIGH`, the part that the picture shows, in the order across, upwards | the whole path |
| | `path`, `directions` | `on`, `off`: the path, and the arrows of direction | `on` |
| `[run]`, at most one, only beside a system | `bytes` | length of the saved run, 1 to 3,000,000 | the run is left out and computed again |
| | `data` | the state of the run in base64, at most 1,000 characters per line; repeated, in the order of the file | the same |
| `[data]`, at most one | `name` | of the file they come from, up to 120 characters | `Data` |
| | `kind` | `pairs` | `pairs`; with another word the part is skipped |
| | `labels` | one per column, separated by semicolons, up to 60 characters each | none |
| | `shown` | `yes`, `no`: the points are drawn in the plane as well | `yes` |
| | `x`, `y` | `LOW to HIGH`, what the picture of the data shows; each axis has a scale of its own | all points |
| | `row` | two or three numbers with spaces between them: x, y and perhaps the standard uncertainty of y; all rows alike, at most 10,000 | the row is left out |
| `[parameter NAME]` | | `NAME` can also be a start value that no line gives, with its time: `x(0)`, `x'(0)` | 1, and 0 for a derivative |

- Results, such as runs and laws that were found, are not saved; they are computed again. A law that was added to the equations is one of them and is saved with its parameters. The one exception among results is a run that the user saves in order to go on with it, `[run]`. It is kept as the engine wrote it. Another version or another system refuses it, and so does a file whose system, values or settings are not those of the run. Then the run starts from its beginning. It is left out if the file would become too large to be opened. Its comparison with a finer run is always done anew, so a file cannot make a result "Measured".

## 5. Palette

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
- Colours are written `#rrggbb`. The names are `paper`, `panel`, `raised`, `sunk`, `mark`, `line`, `edge`, `ink`, `ink2`, `ink3`, `enclosed`, `pos`, `neg`, `tile`, `bad`, `bad-ground`, `grid`, `axis` `curve1` to `curve6`, and `map-low` and `map-high` for the lowest and highest value on a surface. `pos` and `neg` are the tiles with F > 0 and F < 0.

## 6. Foreign and damaged files

- A file with another first line, a file of version 0 or of a later version, a project without any equation, shape, system or data and a palette without any colour are refused with a reason.
- Anything else that makes no sense is skipped. The application names the lines and opens the rest.
- Unknown keys and parts are skipped as well and are lost when the file is saved again.
- Files of more than 4,194,304 characters are refused.
- Opening a file only computes plots. A file cannot start a program, name another file or cause a connection.

## 7. Versions

A change that older applications would misunderstand gets a new number in the first line. Version 2 of projects added space; an older application would have read an equation in space as one of the plane. Version 3 added systems and data; an older application would have saved the project without them. New applications read all earlier versions. Entries that older applications can skip without harm may be added without a new number, such as `tiles = selected`.

The folder `app/testdata/projects` holds files that earlier states of the application have written. The tests read all of them.
