# aratasi interface redesign

Status: built on 2026-12-27, in `scripts/startup/ui_aratasi/studio/`. Sections 1 to 9 are the proposal it was built
from, kept for the reasons behind it. Where the two differ, this first section is right.

## 0. What was built, and what changed on the way

- **No C++ was needed.** The program can already show one 3D view across the whole window. The studio keeps it there
  and draws every control itself, with its own shapes, icons and type. So section 5 no longer holds: no build is
  needed, and nothing of it makes merging new Blender versions harder.
- **The assistant has its own column on the right**, open at the start, as you asked. Rule 4 and the Ask bar in 3.5
  gave way to that. Space opens the search, which can hand a sentence to the assistant.
- **The stages** are Build, Sculpt, Paint, Light, Animate and Finish.
- **Settings of a thing** are on a card beside it. It cannot be pinned to an edge.
- **More** makes the card longer. Everything beyond that is in the Workshop: the full settings beside the view, or one
  expert editor at a time across the window.
- **Finish** also makes films, checks and writes files for 3D printers, and saves for other programs.

**Still the program's own look:** inside the expert editors, its dialogs (open, save, preferences), and the longer
menu behind "More…" on the right button. They have our colours and type, but their shapes are compiled in.

| File | What it holds |
| --- | --- |
| `look`, `paint`, `glyphs`, `thumbs` | Colours, drawing, icons, small pictures |
| `ui`, `canvas`, `shell` | Controls, pointer and keys, the window |
| `work`, `hand`, `handles` | What the controls do, the one tool, the handles on a thing |
| `parts`, `floor`, `film`, `finish`, `home`, `talk`, `skin` | What is on screen |

Measured on the RTX 3060 laptop with four things on the round table it had then: 278 frames a second while turning, of which the
controls take 1.2 ms each, and no drawing at all while nothing moves.

## 1. Why it still looks like Blender

Version 1.0.0 changed the **colours, words and number of buttons**. It kept the **skeleton**. People recognise
Blender by where things are and how the controls are shaped, before they read a single label.

| What gives it away | Now | Blender |
| --- | --- | --- |
| Tabs along the top | Model, Sculpt, Paint... | Layout, Modeling, Sculpting... |
| Second bar under it | Object Mode, View, Select, Add, Object | The same |
| Left edge | Vertical strip of tools | The same |
| Right edge | Object tree above, settings below | The same |
| Bottom edge | Thin status bar with mouse hints | The same |
| Middle | Dark view, endless grid, red and green lines, axis ball, four round buttons, 3D cursor | The same |
| Controls | Small grey raised boxes, packed tightly | The same shapes, recoloured |
| Icons | Blender's set, still orange and teal in the tree | The same |
| Start | Picture pop-up over a grey cube | The same |
| "All settings" | Drops the user into the whole Blender interface | It *is* Blender |

A new theme cannot fix this. The layout, the 3D view and the shape of the controls have to change.

### Faults to fix along the way

- **The settings are pushed off the screen.** With Assistant and Guide open, as on first run, the settings for
  the selected object start below the bottom of a 940-pixel-high window.
- **Up to six bright green items at once** (stage, tool, Solid, Guide, Assistant, Render), so none stands out.
- **Unreadable text:** the ticked "Open when aratasi starts" label, and the highlighted row in menus, are dark
  on dark.
- **Focus** removes everything, with no visible way back.
- **Leftover Blender colours:** blue selected rows and orange object names.

## 2. The idea: a studio table, not a control panel

The object sits on a table in a bright room. It fills the window. Tools lie on the bench in front of you.
Settings appear beside the thing you touched. Everything else stays in a drawer until you ask.

Four rules decide every screen:

1. **One canvas.** The 3D view fills the window. No tiled editors, no split lines.
2. **Left is where you are, bottom is what you do, beside the object is how it is.** The right side is empty.
3. **One bright thing at a time.** Only the current tool or the main action is filled with colour.
4. **Nothing opens by itself.** Assistant, guide and object list are called when wanted.

### Current

```
+----------------------------------------------------------------------------+
| logo File Edit [Model|Sculpt|Paint|...] [Search]  Guide Assist Focus Render|
+--------------------------------------------------------+-------------------+
| Object Mode  View Select Add Object   Solid Preview .. | In this scene     |
| [Select]                                         (axes)|  v Collection     |
| [Move  ]                                           (o) |    Cube           |
| [Turn  ]             dark view, endless grid       (o) +-------------------+
| [Scale ]                                           (o) | Assistant         |
| [Add   ]                                           (o) | Guide             |
| [Edit  ]                                               | (settings below)  |
+--------------------------------------------------------+-------------------+
| RTX 3060   memory          mouse hints                      Nothing to fix |
+----------------------------------------------------------------------------+
```

### Proposed

```
+----------------------------------------------------------------------------+
| (logo) Chair                                             [ Take picture ]  |
|                                                                            |
|  Model                                                                     |
|  Sculpt                      ___                                           |
|  Paint                      |   |        .-----------------------.         |
|  Animate                    |___|--------| Chair                 |         |
|  Light                      /___/|       | Width          45 cm  |         |
|  Picture                    | | ||       | Height         90 cm  |         |
|                             |   |        | Material    (o) Oak   |         |
|                          .-----------.   | Edges        Rounded  |         |
|                         (    table    )  | More                  |         |
|                          '-----------'   '-----------------------'         |
|                                                                            |
|               .------------------------------------------.                 |
|  Objects 3    |  Select   MOVE   Turn   Size  |  Add  +  |     View: Front |
|               '------------------------------------------'                 |
|                 Ask or search...                   Space                   |
+----------------------------------------------------------------------------+
```

There are no bars and no columns. Every edge that identifies Blender is either empty or does a different job.

## 3. The parts

### 3.1 Stage list (left)
Replaces the top tabs. Six plain words, larger than other text, no boxes or icons. The current one is dark and
bold, the others are grey. When the pointer is over the canvas and a stroke or drag is under way, the list fades.

### 3.2 Bench (bottom centre)
Replaces the left strip. One floating tray with at most eight large tools, drawn as our own pictures with a word
below each. Its contents depend on the stage:

| Stage | On the bench |
| --- | --- |
| Model | Select, Move, Turn, Size, Add, Shape (edit points) |
| Shape, inside Model | Select, Move, Pull, Inset, Round, Slice, Done |
| Sculpt | Draw, Clay, Inflate, Grab, Smooth, Flatten, Crease, Mask, each with a picture of its stroke |
| Paint | Brush, Soft, Smear, Soften, Fill, Erase, plus the current colour as a large well |
| Animate | Move, Turn, Size, Save pose, with the film strip above (3.6) |
| Light | Light presets as small pictures, Add lamp |
| Picture | Draft, Good, Best with their times, Size, Film |

"Object Mode" disappears as a phrase. *Shape* and *Done* replace the mode menu. The View, Select, Add and Object
menus move into the right-click menu and search.

### 3.3 Object card (beside the selection)
Replaces the settings column. It is a small card joined to the object by a thin line, with the four to six
settings that matter.

- It takes the free side of the object, left or right, and stays put while you drag. It only moves when the
  selection changes, so it never chases the pointer.
- With nothing selected there is no card.
- In Sculpt and Paint it becomes a brush card with Size and Strength.
- **More** makes the card taller and shows the deeper settings in the same style (see 3.8).
- It can be pinned to an edge for people who prefer a fixed place.

### 3.4 Objects drawer (bottom left)
*Built differently: since 2026-12-27 this is the project list, a tree of the scene and of a folder of files.*

Replaces the object tree. The button shows a count. It opens a sheet of picture tiles grouped as Things, Lights
and Cameras, each with a name and an eye. Collections appear, as "Groups", only once the user has made one.

### 3.5 Ask bar (bottom)
Search and the assistant become one field, opened with Space.

- Typing filters actions at once. If nothing matches, or the text is a sentence, Enter sends it to the assistant.
- The reply opens as a sheet above the bar: what will change, then **Do it** or **Cancel**; afterwards **Undo**.
- Provider, API key and online access move to Preferences. They are set up once and do not belong on the canvas.
- Every existing safeguard stays: ask before a script, show the full script, keep a copy of the file.

### 3.6 Film strip (Animate only)
Replaces the timeline editor for simple use. A ribbon of small pictures, one per saved pose, spaced by time. Drag
a picture to change when it happens. Play is one round button. There are no frame numbers until you zoom in.

### 3.7 Home (start)
Replaces the pop-up over a cube. It is a full page:

```
  aratasi

  What do you want to make?
  [ A chair, a head, a room...                                  ]

  Continue        (picture)      (picture)      (picture)
                  Chair          Kitchen        Bouncing ball

  Start from      Empty table    Guided chair   Clay ball    Open file
```

New projects open on an empty table, without the default cube, lamp and camera. The existing health check already
offers a light and a camera when they are missing.

### 3.8 "More" instead of "All settings"
Today this is the biggest relapse: one click shows the full Blender interface. Proposed instead, in three levels:

1. **Card:** the few settings that matter.
2. **More:** a taller sheet in our style, grouped as Shape, Surface, Motion, Physics and Output.
3. **Expert editors:** nodes, curves, UV, video and scripting open one at a time, full window, with a "Back to
   table" button. They keep Blender's inner workings, with our colours, icons and controls.

The untouched Blender layout stays available in Preferences as "Classic layout", because tutorials and add-ons
depend on it. It is no longer one click away on the main screen.

### 3.9 Guide and health
- The **guide** becomes one small note next to the thing it talks about ("Pull this edge up"), not a list in a
  column. The full step list opens from the note.
- **Health** is silent when all is well. When something is wrong, one line appears above the bench with its fix
  button. Graphics card and memory details move to Preferences and to the Picture stage.

## 4. The look

### Light first, with a night version
Going from a dark tool to a bright studio is the single most visible change, and few 3D programs do it. The brand
already has the paper colour. Night uses the same layout and can follow the Windows setting.

| Role | Day | Night |
| --- | --- | --- |
| Backdrop behind the object | `#D9DBDA`, neutral grey so colours are judged fairly | `#24282A` |
| Cards and bench | Washi `#F3F1EA` | `#161D21` |
| Text | Sumi `#111619` | Washi `#F3F1EA` |
| Quiet text | `#55605B` | `#A9B4B0` |
| Main action, current tool | Matsu `#17664F` with Washi text | Moegi `#B5E550` with Sumi text |
| Selected object outline | Matsu | Moegi |
| Selected points | Beni `#FF5A6E` | Beni |

Moegi on paper has a contrast of only about 1.3 to 1, so it is not used for text or buttons by day. Matsu has
about 6 to 1. Beni finally does the job the brand guide gave it: the selected vertex, and nothing else. Errors,
which use Beni today, need a different red, for example `#B3261E` by day.

### The 3D view
- The **flat, endless grid with its red and green axes**, as in Blender, and a soft shadow under each thing. The
  first version had a round table instead. It was tried and turned down on 2026-12-27.
- No 3D cursor.
- Cameras and lamps are hidden except in Light and Picture, where they are drawn as small solid objects, not wires.
- One **View** button (Front, Side, Top, Camera, Free) replaces the axis ball and the four round buttons.
- Handles on the object: a flat ring to turn, corner brackets to resize, a dot to move, in place of three arrows.

### Controls
- A setting is **a line of text**: name on the left, value on the right, a hairline below. No box. Drag anywhere
  on the line to change it, click the value to type.
- Rows are 36 px high (about 20 today), and bench tools 64 px.
- Three text sizes: 20 for titles and stages, 14 for settings, 12 for hints. Today nearly everything is one size.
- Cards have 14 px corners and one soft shadow. Things inside cards have no outline and no second card.
- Choices such as materials and light presets are shown as **pictures**, not as lists of words.

### Icons
A new set of about 60, drawn from the logo's folded facets: two-tone, no outline, single colour family. That covers
everything outside the expert editors. Blender has almost 800, and the rest can stay until later.

### Motion
Cards grow out of the object in about 150 ms and close faster. The view glides between stages. Nothing moves while
the user is dragging, and all of it is off when Windows asks for reduced motion.

## 5. What it takes

Python scripts can replace what is *inside* Blender's regions, but not where they may go or how a button is
drawn. That is why 1.0.0 stopped where it did. A result that does not look like Blender needs C++ changes.

| Change | Python only | Needs C++ | Where |
| --- | :---: | :---: | --- |
| Light and night colours, outlines, readable text | yes | | `ui_aratasi/brand.py` |
| Single canvas, no tree or settings column | yes | | `aratasi/tools/build_layout.py` |
| Hide grid, axes, 3D cursor, axis ball | yes | | View overlay settings |
| Slim bench at the bottom | yes | | The view's tool header can be moved to the bottom |
| Tall floating bench with pictures | | yes | `editors/screen/area.cc`, `space_view3d` |
| Object card beside the selection | rough version | yes | Can build on the floating region used by `interface_region_hud.cc` |
| Remove the top and status bars | | yes | `editors/screen/screen_edit.cc` |
| Text-line controls, row height, corners, shadows | colours only | yes | `editors/interface/interface_widgets.cc` |
| Three text sizes | | yes | `interface_style.cc`, layout code |
| Solid lamps and cameras | rough version | yes | Overlay drawing |
| New icons | in our own panels | yes, for all | `release/datafiles/icons_svg`, compiled in |
| Home page | rough version | yes | `wm_splash_screen.cc` |
| Film strip | rough version | yes | New drawing code |

**Costs to accept**

- **Merging new Blender versions gets harder.** Today nearly everything is in one separate folder. To limit the
  damage, new C++ goes in its own files, with short, marked hooks in Blender's files.
- **Every C++ change needs a build.** The last cloud build took 1 hour 40 minutes, and starting one needs a push,
  which you have asked me not to do. I found no compiler on this PC, and drive C: has about 6 GB free. A local
  build setup would make this work much faster, but needs space first.
- **Add-ons** that draw in Blender's sidebar need a home: an "Add-ons" group inside More.
- **Performance:** picture tiles and pose pictures must be made in the background and kept, or heavy scenes will
  stutter.

## 6. Order of work

**Step 1: change the silhouette (Python only, no build needed).** Light theme, single canvas, no columns, bench at
the bottom, stages on the left, clean 3D view, assistant and guide closed at start, the faults in section 1 fixed.
The stage list can use the view's existing left region. The top bar cannot be removed yet, so it is emptied down to
logo, name and Take picture. Settings use a plain panel floating over the view's right side for now.
*Runs on the preview copy you already have, so you can judge the direction before any C++ is written.*

**Step 2: change the controls (C++).** Text-line settings, row height, text sizes, corners, shadows, no top or
status bar, tall bench, new icons. *This is what removes the last of the Blender feel.*

**Step 3: new ways of working (C++ and Python).** Object card with its line, objects drawer, Ask bar, Home, round
table, new handles.

**Step 4: the deep end.** Film strip, More sheet for every setting, restyled expert editors.

If only one step is done, it should be step 1. If the goal is that nobody recognises Blender, step 2 is required.

## 7. How to tell that it worked

1. **Blur test.** Shrink a screenshot to 160 pixels wide next to Blender's. The two must not share any edge
   layout.
2. **Name test.** Show five Blender users a screenshot for five seconds and ask which program it is. Today I would
   expect "Blender". Target: at most one of five says so.
3. **First-use test.** Someone new makes and colours a chair without help, no slower than in 1.0.0.
4. **Readability.** All text at least 4.5 to 1 contrast, in day and night, including selected and highlighted.
5. **Existing tests** still pass: load, actions, assistant and screens.

## 8. What will still be Blender

- Node, curve, UV and video editors will be recognisable to anyone who knows them, even when restyled.
- Files stay `.blend`, and familiar shortcuts (G, R, S) stay unless you decide otherwise.
- The licence notices and the credit in About must stay.

## 9. Decisions for you

| # | Question | My recommendation |
| --- | --- | --- |
| 1 | Light by default? | Yes, with night one click away. It is the most visible change. |
| 2 | Accept C++ changes and harder merges? | Yes. Without them it stays a themed Blender. |
| 3 | Hide the classic layout in Preferences? | Yes, but do not delete it. |
| 4 | Object card beside the object, or fixed on the right? | Beside the object, with a pin. |
| 5 | Start on an empty table without the cube? | Yes. |
| 6 | Who comes first, newcomers or Blender users? | Newcomers, as in 1.0.0. Blender users keep shortcuts and classic layout. |
