# aratasi changes

## Unreleased

- A new screen, the studio. Your things stand on a grid floor that fills the window. There are no bars, tabs,
  tiled editors or object tree. Stages are on the left, tools on a bench at the bottom, and the settings of a thing
  on a card beside it. It is light by day, with a night version.
- Click a thing to choose it, drag it to move it over the floor, drag beside it to look around. A ring turns it, dots
  stretch it, an arrow lifts it. Sizes can be dragged or typed, with units.
- A first page with four guided projects and your recent files, materials shown as balls, a film strip of
  poses, and a picture that is developed in front of you.
- The first start asks once which layout you want: the studio, or the classic one with many panes. Change it later in
  the menu under Set up aratasi, or at the top of the Preferences.
- The studio stays on screen. The corner of the window and several shortcuts used to bring the classic layout back by
  accident.
- The assistant shows what it is doing while it works (Thinking, Modeling, Sculpting, Animating and so on), and says
  when it has finished, in how many steps and how long.
- The project list (button **Project**): everything in the scene and every file of a folder you open, in one tree. Open
  a folder you have, or make a new one with places for scenes, models, pictures and renders. Files are opened, put into
  the scene, renamed or shown in their folder from there, and pictures are saved in the project.
- Everything has a name, and every name can be changed: things, materials, effects, files, folders, and parts of a
  shape (choose points in Reshape, right button, *Name these points*). The names can be written over the scene.
- Point the assistant at anything: type `@` and its name, press the `@` beside it in the list, or use the right button.
- Skills: the assistant is sent a short guide on how to do that kind of work well, chosen by what you ask and by the
  stage you are on. It works with every model. They are text files in `ui_aratasi/assistant/skills`.
- The assistant's work is tested before a request counts as finished. aratasi measures the scene for parts that hang in
  the air, sink into each other or lie at the feet of what should carry them, for broken shapes, for movement that
  cannot be seen and for changes nobody asked for. What it finds goes back to the assistant to put right, then the result
  is compared with the request. It ends after a few rounds, and says what is left.
- Every step of the assistant is measured, whether it works or not, and it is told at once what changed, in numbers. A
  value that is not what the step asked for is an alert, which the conversation shows as well. For commands and scripts
  it can say what it expects. Numbers in your request, such as "3 cm thinner", are held against the result too.
- Seven places for the assistant to run: your own Claude, ChatGPT or Google account (through Claude Code, Codex or
  Antigravity, signed in by you), a Claude API key, OpenRouter, Kilo, or a model on this computer. The top of the
  assistant says which one is in use; a press on it changes it. Antigravity is used only after you accept its warning.
- A thing made of several objects can be moved as one by the assistant: the parts are tied to it where they are. Parts that
  would stay behind, or that jumped because a script tied them, are noticed and put back.
- aratasi is made by Xplosion Studio, and says so.
- A click beside the box you type in no longer sends what was typed.
- Things can be made to bounce, hop, spin, swing, float, shake or grow by asking. The movement fits the size of the
  thing, and it plays as soon as it is made, with a button to stop it or watch it again.
- The conversation scrolls with the wheel, with two fingers on a touchpad, or by its bar.
- "All tools" opens every menu there is, for whatever the screen does not show.
- Home asks before it replaces work that is not saved, and has a way back to the scene.
- The assistant asks before it uses nodes that read a file from the computer.
- The helper scripts beside the program work when the name of the Windows account has a space in it.
- Space finds anything. The right mouse button shows a short menu for the thing under the pointer.
- The expert editors open one at a time from the Workshop, each with a button back to your scene. The classic layout
  is still there, one step further away.
- The assistant has a column of its own on the right, open when aratasi starts (a switch turns that off).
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
