# aratasi 1.0.0 status, 2026-12-27

## Try it

Double-click **`C:\Users\HP VICTUS\Documents\Projects\aratasi-preview\aratasi-launcher.exe`**

It is aratasi with its own name, icon, splash picture and interface. It keeps its settings in
`%APPDATA%\Aratasi`, separate from your Blender.

**One shortfall: no OptiX.** Your RTX 3060 renders through the older CUDA path, which is usually a good deal
slower. The cloud build did not have NVIDIA's OptiX headers. I have changed the build file to fetch them, but
that only takes effect, and can only be tested, with the next build. AMD ray tracing and Intel graphics cards
are not switched on either.

## The assistant

It now opens by itself in a column down the left. Close it with its **×**; the **Assistant** button at the top
brings it back. **Restart aratasi to get these changes.** Then choose one:

- **This computer:** free and private, through Ollama. Choose `gemma4:latest`. A first request took about a
  minute and a half while the model loaded; later ones about 10 seconds.
- **Claude (online):** tick *Allow online access*, press *Add API key*, and paste a key from
  platform.claude.com. Use is billed to that account.

Type what you want and press **Send**. **Add reference picture** gives it something to model from.

### What it can do now

- Every command and every setting, so anything you can do by hand it can attempt.
- Exact modelling: it reads coordinates, picks faces by description ("the top ones"), moves points.
- Sculpting with 25 of the real brushes, aimed at points on the surface.
- Looking from the front, side, top or as a wireframe, checking a mesh for holes and overlaps, undoing its steps.
- Close-up views of a detail, at a width you could measure.

### Precision and small changes

Ask for "a bit taller" or "3 mm wider at the rim" and it has the tools to do exactly that: it measures, changes
only the part meant, keeps the object standing where it was, and tells you the old and new numbers. Say "less" and
it works from those numbers.

- Numbers are kept to a hundredth of a millimetre. Sums are worked out by the program, not by the AI.
- Round things and mathematical shapes are built from their profile or formulas, not by eye.
- **What the tools cannot fix:** which part you meant, and how much "a bit" is, are still the AI's judgment. Say the
  number when it matters.
- Checked with the local `gemma4`: "make the cup slightly taller" made it 10% taller (0.10 to 0.11 m), still
  standing on the table. My first try found it sinking 5 mm into the table, which is now fixed.

### What it still asks you about

Anything that reaches outside the scene: saving, opening or exporting files, running a script, add-ons,
preferences, quitting, the clipboard. It cannot press its own **Allow** button. Tick *Ask before every change*
if you want to approve everything.

### Limits

- **How good a model turns out depends mostly on the AI model**, not on these tools. Do not expect finished
  ultrarealistic sculpts from a single sentence. No request has been sent to Claude.
- Twist brushing needs a circling hand, which points cannot express; it rotates the selection instead.
- Undo of its own steps needs the window, and stops if you have done something since.

## Blender's name

Menus, tooltips, settings, messages and reports now say **aratasi**. This needs no new build; restart aratasi.
The helper scripts beside the program are renamed too (they were also broken: they started a missing `blender.exe`).

**Waits for the next build** (compiled text): the version shown for recent files, the old-processor and unsupported
graphics card messages, file-type errors and the thumbnail handler, the animation player's title, and the default
asset folder, which becomes `Documents\aratasi\Assets` for new setups.

**Left as it is, on purpose:**

- The credit in About, and the copyright and licence files. The licence requires them.
- Help menu links to Blender's website, donations and source authors. They go to Blender, so renaming them would
  mislead. I can remove the links if you prefer.
- `.blend` files, `bpy`, add-on ids, and files the program loads by name (`blender.shared`, `blender_cpu_check.dll`).
- What other programs read: details written into exported files and pictures, the name given to graphics drivers,
  and `--version` output, which the report script reads.
- Command-line help, the Python reference, and the installer and Store templates, which we do not build.
- Other interface languages: their translations still name Blender.
- Code, comments and source folders. Renaming them would make every future merge conflict.

## Version 1.0.0

The About window says 1.0.0. The corner of the splash picture and the window title still say 5.2.6, because
those are compiled: they change with the next build. Changes are listed in `aratasi/CHANGELOG.md`. The tag
`v1.0.0` is on your PC only.

## Where things stand

- The cloud build succeeded (1 hour 40 minutes): https://github.com/Esodi/aratasi/actions/runs/51953739067
- It was built from what GitHub had (the rename and the build workflow). I added the new interface and the
  graphics card kernels (from the official Blender 5.2.6) to the copy on your PC.
- On that copy, with the changes above: load check passed, actions 117, assistant 287, screens 17, sculpting
  and undo 51, all passed (load, assistant and sculpting again after the precision work). A local model (gemma4) did a real request correctly. A small CUDA render ran on the
  RTX 3060.
- All later work is committed on your PC only, on branch `aratasi`. Nothing has been pushed since you asked me
  not to.
- The copy takes 0.8 GB. Your C: drive is nearly full (about 3.4 GB free).

## What you get

- **Six stages** along the top: Model, Sculpt, Paint, Animate, Light, Render, each with a short labelled tool rail.
- **One column on the right** with only what the stage needs. "All settings" brings back every control.
- **The assistant's own column** on the left.
- **A guided first project**: chair, head, room or bouncing ball, each step by hand or with "Do it for me".
- **Render quality in three choices** (Draft, Good, Best), with time estimates learned from your own renders.
- **Health checks**, such as a missing camera, no light, a lamp hidden inside an object, or rendering on the
  processor when a graphics card is there.
- **An assistant**. It can use Claude (online, needs your API key) or a model running on this computer
  (Ollama). Nothing is sent until you press Send. It saves a copy of your file before changes. A script you allow
  can do anything a program on your computer can, so allow only one you understand.
- Its own theme, font and welcome screen. The files live in `scripts/startup/ui_aratasi/`, so merging new
  Blender releases should not conflict.

## A second review of the assistant

I had a separate reviewer read the assistant's code. It found real problems, which are now fixed and tested:

- After "Go back to before", saving wrote into a temporary folder that is later cleared out. The earlier copy
  now opens as a new file beside yours.
- The question "May the assistant do this?" could show the model's own description instead of what would
  happen. It is now written from the real action.
- A long line in a script was cut off at the edge of the panel. Lines now wrap, and a script too long for the
  panel has to be opened before "Allow" works.
- The assistant could change the scene while you were rendering or sculpting. It now waits.
- Smaller ones: a redirect could have carried your API key to another address, some online Ollama models were
  offered as local, and the assistant's preview render could change your scene.

## Measured

On your i7-12700H, processor only, with the official Blender 5.2.6, 16 threads, one 1280x720 scene, one run each:

| Quality | Time | Against the default settings |
| --- | --- | --- |
| Default settings | 133 s | |
| Best | 127 s | about the same |
| Good | 31 s | 4.3 times as fast, pictures look the same (differs by 0.3 of 255) |
| Draft | 3 s | half size and noisier |

The speed comes from better settings, not from a faster render engine. The graphics card was not measured,
because your own renders were using it. Measure it with `aratasi/tools/benchmark.py`.

## What it does not do

- **Most of Blender's deeper weaknesses are untouched**: a slow viewport in heavy scenes, very high detail
  sculpting, large simulations, precision for engineering, and its open bugs. Those are in the C++ core. What
  is addressed is mainly that it is hard to learn, plus render setup and some common mistakes.
- **It is not a text-to-3D generator.** The assistant builds with the same tools you have.
- **No request has been sent to Claude.** That needs your key and costs money. The assistant was tested
  against a stand-in server.
- **Small local models are weak at this.** `llama3.2` (3B) calls the tools, but often with wrong details.
- **"Every control" is still laid out as before.** It is the original interface under our names and colours.

## Decisions I made for you

- Newcomers first, keeping Blender's familiar shortcuts as the default, with a mouse-first option.
- The assistant is open at start, as you asked, and uses Claude Opus 5.6. Claude Opus 5.6 needs 30-day data
  retention on the account. It may take up to 150 steps for one request, which costs more than before on Claude.
- Built-in screens are replaced while the program runs, instead of editing Blender's files. If one of ours
  fails, the built-in one is shown.

## Waiting for you

1. Try it and tell me what feels wrong.
2. Say when I may push. A push also starts a new cloud build, which should add OptiX.
3. If you want the assistant checked with Claude, add your API key in its panel.
4. The logo and branding have not had your approval yet.

## For development

```powershell
cd aratasi/tests
.\run.ps1 -Exe <blender or aratasi exe> -Test test_load.py
.\run.ps1 -Exe <blender or aratasi exe> -Test test_actions.py
.\run.ps1 -Exe <blender or aratasi exe> -Test test_assistant.py
.\run.ps1 -Exe <blender or aratasi exe> -Test test_screens.py -Window   # saves a picture of every screen
.\run.ps1 -Exe <blender or aratasi exe> -Test test_sculpt.py -Window    # brush strokes and undo
```

`aratasi/tools/try.ps1 -Exe <Blender 5.2 program>` opens the repository's current scripts with their own settings.
`aratasi/tools/build_layout.py` rebuilds the six workspaces.
