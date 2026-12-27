# aratasi 1.0.0 status, 2026-12-27

## Try it

Double-click **`C:\Users\HP VICTUS\Documents\Projects\aratasi-preview\aratasi-launcher.exe`**

It is aratasi with its own name, icon, splash picture and interface. It keeps its settings in
`%APPDATA%\Aratasi`, separate from your Blender.

**One shortfall: no OptiX.** Your RTX 3060 renders through the older CUDA path, which is usually a good deal
slower. The cloud build did not have NVIDIA's OptiX headers. I have changed the build file to fetch them, but
that only takes effect, and can only be tested, with the next build. AMD ray tracing and Intel graphics cards
are not switched on either.

## Opening the assistant

Press **Assistant** at the top right. A panel appears on the right. (If aratasi was open before 2026-12-27,
close it and open it again first.) Then choose one:

- **This computer:** free and private, through Ollama. Choose `gemma4:latest`. A first request took about a
  minute and a half while the model loaded; later ones about 10 seconds.
- **Claude (online):** tick *Allow online access*, press *Add API key*, and paste a key from
  platform.claude.com. Use is billed to that account.

Type what you want and press **Send**. **Set Up aratasi** on the welcome screen had drawn itself unreadably;
it is fixed.

## Version 1.0.0

The About window says 1.0.0. The corner of the splash picture and the window title still say 5.2.6, because
those are compiled: they change with the next build. Changes are listed in `aratasi/CHANGELOG.md`. The tag
`v1.0.0` is on your PC only.

## Where things stand

- The cloud build succeeded (1 hour 40 minutes): https://github.com/Esodi/aratasi/actions/runs/51953739067
- It was built from what GitHub had (the rename and the build workflow). I added the new interface and the
  graphics card kernels (from the official Blender 5.2.6) to the copy on your PC.
- On that copy: load check passed, actions 117, assistant 144, screens 17, all passed. A normal start works
  twice over, and a small CUDA render ran on the RTX 3060.
- All later work is committed on your PC only, on branch `aratasi`. Nothing has been pushed since you asked me
  not to.
- The copy takes 0.8 GB. Your C: drive is nearly full (about 3.4 GB free).

## What you get

- **Six stages** along the top: Model, Sculpt, Paint, Animate, Light, Render, each with a short labelled tool rail.
- **One column on the right** with only what the stage needs. "All settings" brings back every control.
- **A guided first project**: chair, head, room or bouncing ball, each step by hand or with "Do it for me".
- **Render quality in three choices** (Draft, Good, Best), with time estimates learned from your own renders.
- **Health checks**, such as a missing camera, no light, a lamp hidden inside an object, or rendering on the
  processor when a graphics card is there.
- **An assistant**, off until you turn it on. It can use Claude (online, needs your API key) or a model running
  on this computer (Ollama). It asks before running any script and saves a copy of your file before changes.
  A script you allow can do anything a program on your computer can, so allow only one you understand.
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
- **It is not a text-to-3D generator.** The assistant builds with shapes, materials, lights, animation and
  Python.
- **No request has been sent to Claude.** That needs your key and costs money. The assistant was tested
  against a stand-in server.
- **Small local models are weak at this.** `llama3.2` (3B) calls the tools, but often with wrong details.
- **Not every trace of Blender is gone.** "Every control" is Blender's own interface, some tooltips and
  settings pages name Blender, files are still `.blend`, and the licence requires the credit in About.

## Decisions I made for you

- Newcomers first, keeping Blender's familiar shortcuts as the default, with a mouse-first option.
- The assistant is off by default and uses Claude Opus 5.6 when turned on. Claude Opus 5.6 needs 30-day data
  retention on the account.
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
```

`aratasi/tools/try.ps1 -Exe <Blender 5.2 program>` opens the repository's current scripts with their own settings.
`aratasi/tools/build_layout.py` rebuilds the six workspaces.
