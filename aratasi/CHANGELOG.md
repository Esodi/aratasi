# aratasi changes

## Unreleased

- The assistant has a column of its own down the left, and is open when aratasi starts (a tick box turns that
  off). The tools and settings keep the right hand side. A window too narrow for both puts it back on the right.
- The assistant can use every command and every setting. It chooses points, edges and faces by description, moves
  them exactly, sculpts with real brushes, edits material and geometry nodes, looks from the front, side, top or
  as a wireframe, compares with a reference picture you attach, checks a mesh for faults, and undoes its own steps.
- It asks first before anything that reaches outside your scene: files, scripts, add-ons, preferences,
  quitting, the clipboard.
- A ticked box's label was dark on a dark panel.
- Precision: the assistant measures, has sums worked out for it, places one object exactly against another, builds
  surfaces from profiles and formulas, and reshapes chosen points by exact distances, factors and angles. Numbers
  are read to a hundredth of a millimetre, and each change reports the values before and after.
- A resized object stays standing where it was instead of growing from its middle.
- Menus, tooltips, settings, messages and reports say aratasi instead of Blender. The helper scripts beside the
  program are renamed, and no longer try to start `blender.exe`.

## 1.0.0 (2026-12-27)

The first version. Built on Blender 5.2.6 LTS, and it opens and saves the same `.blend` files.

### In it

- Six stages (Model, Sculpt, Paint, Animate, Light, Render), one column of settings for the stage, and every
  control one click away.
- A guided first project, three render quality choices with time estimates, and health checks.
- An assistant, off until you turn it on with the **Assistant** button: Claude online with your own API key, or a
  model running on your computer through Ollama. It asks before running a script and keeps a copy of your file
  before changing it.
- Its own name, icons, splash picture, colours and typeface.

### Known limits

- AMD ray tracing acceleration and Intel graphics cards are not switched on.
- The assistant has not yet been tried against Claude itself.
- A slow view in heavy scenes, very high detail sculpting and large simulations are as they were.
