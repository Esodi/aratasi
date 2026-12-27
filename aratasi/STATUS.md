# aratasi 1.0.0 status, 2026-12-27

## Try it

Double-click **`aratasi-launcher.exe`** in the folder `aratasi-preview`, which is beside this project's folder.

It is aratasi with its own name, icon, splash picture and interface. It keeps its settings in
`%APPDATA%\Aratasi`, separate from your Blender.

**One shortfall: no OptiX.** Your RTX 3060 renders through the older CUDA path, which is usually a good deal
slower. The cloud build did not have NVIDIA's OptiX headers. I have changed the build file to fetch them, but
that only takes effect, and can only be tested, with the next build. AMD ray tracing and Intel graphics cards
are not switched on either.

## The assistant

It opens by itself in its own column on the right. Close it with its **×**; the **Assistant** button at the top
brings it back. Press **Set up**, the gear, or the name at the top of the column (it says what is in use) and choose
one. The online ones need *Allow aratasi to go online*.

- **Claude Code:** your own Claude account, through Anthropic's program, which must be installed. Press **Sign in**
  and sign in on the page that opens; aratasi never sees your password. Use counts against your plan's limits.
- **Codex:** your ChatGPT account, or the OpenAI key Codex is signed in with, through OpenAI's program.
- **Antigravity:** your Google account, through Google's program, version 1.6.4 or newer. Read the warning in the
  settings and switch on *I accept this risk* first.
- **Claude API key:** press *Add it* beside *Key* and paste a key from platform.claude.com. Billed to that
  account.
- **OpenRouter** or **Kilo:** add that service's key the same way. Claude models are offered first; **All models**
  searches the rest, with prices. Free models are weaker, and some keep what you send and learn from it.
- **This computer:** free and private, through Ollama. Choose `gemma4:latest`. A first request took about a
  minute and a half while the model loaded; later ones about 10 seconds.

With Claude Code, Codex and Antigravity, the company's program does the thinking and is given aratasi's tools, so the
same questions are asked as with the others. Your own notes and tool servers in those programs are not used.

- Claude Code is started with its own tools (command line, files, web) switched off.
- Codex is run in the mode OpenAI has for programs that bring their own tools: the model is offered aratasi's only.
- Antigravity runs as an agent of aratasi's own that lists no tools, in a home and folder of aratasi's. Three harmless
  ones remain (its background tasks, listing and reading resources); commands, files and the web are refused as well.
  It passes on only small pictures, so Gemini sees the scene at 640 pixels across or less, and it cuts long answers
  at 10,000 characters. Expect it to judge looks less well than the others.

**Before you use Antigravity:** Google's terms allow running its program inside another one, but some people say their
account was suspended (reports from December 2026, cause not known), and Google's appeal form still names third-party
software as a violation. It is not for anyone under 18, and Google may keep what you send and learn from it, depending
on your account settings.

**Before you give aratasi to other people, or sell it:** ask Anthropic whether a program may put its own screen over
Claude Code signed in with a person's plan (their terms do not say plainly). OpenAI's Codex documentation says this way
of signing in was never permitted for commercial or hosted services; for those it offers *Sign in with ChatGPT*, which
has a waiting list.

What has been tried: a real request through Claude Code, before its connection was rebuilt. Since then all three
programs have been run for real (Claude Code 2.1.358, Codex 0.180.0, Antigravity 1.6.4) with a stand-in for the
company's model. No real ChatGPT or Google account has been used. OpenRouter and Kilo only against a stand-in
service, not yet with a real key.

Type what you want and press Enter. The camera button gives it a picture to model from.

### Pointing at things

Type `@` in the box and a few letters: a list shows what they may mean, and Enter takes the first. The `@` beside a
name in the **Project** list and *Point the assistant at it* under the right button do the same. Whatever is chosen in
the scene is told to it as well, so "make this wider" works.

It sees the names of files in the folder you opened, and nothing outside that folder. A file you point at is brought in
without asking; any other file only after your yes. With an online choice, those names go online with your request.

### Skills

`scripts/startup/ui_aratasi/assistant/skills` has a guide each for modeling, sculpting, animating, materials, lighting
and pictures, and 3D printing. aratasi picks the one or two that fit your words and the stage you are on, and sends them
with the request, so a small model gets them without having to ask. The conversation says which guide it works by. To
change how it works, edit the text. To add a skill, add a file that begins the same way.

### It checks its own work

Like tests for code.

Already while it works, each step is measured before and after. The assistant reads what really changed, and a
DEVIATION wherever that is not what it asked for: "Seat height: expected 0.45, measured 0.4". You see these as "Not as
expected". Something left hanging because what carried it changed is reported by the same step.

When the assistant says it has finished, aratasi does not take its word for it:

1. **Tests.** The scene is measured. Does something hang in the air, sink into what carries it, or reach under the floor?
   Is a shape inside out, or made twice? Does it move if movement was asked for? Did anything change that was not meant?
   Did "a bit" become a lot? Did a step fail without being done another way?
2. **Repair.** What is found goes back to the assistant with the numbers, and the tests run again. At most three times.
3. **Comparing.** It gets a measured list of what it made and compares it with your request. A model that sees pictures
   also looks at it from several sides. If it changes something, the tests run again.
4. **Telling you.** The last line says that nothing was found wrong, or what is left for you to look at.

The tests know shapes, places and movement. They do not know taste: whether a face looks like the person you had in mind
is for you to say. Each round is one more request to the model, which costs time, or money with a paid one. The switch is
*Check its own work* in the assistant's settings.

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
preferences, quitting, the clipboard. It cannot press its own **Allow** button. Switch on *Ask me before every
change* if you want to approve everything.

### Limits

- **How good a model turns out depends mostly on the AI model**, not on these tools. Do not expect finished
  ultrarealistic sculpts from a single sentence.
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
- On a test copy with everything above: actions 117, assistant 296, project and skills 95, movements 24, wording 13,
  plain screens 17, sculpting and undo 51, and the studio 240 in five parts, all passed. The studio's tests use a simulated mouse
  and keyboard in a real window, also at 1100 by 700.
- Earlier, a local model (gemma4) did a real request correctly, and a small CUDA render ran on the RTX 3060.
- **One thing my tests did to your PC:** early runs overwrote `%TEMP%\quit.blend`, the file behind *Recover Last
  Session*, which Blender and aratasi share. It held a test scene afterwards. Tests now use a folder of their own.
- All later work is committed on your PC only, on branch `aratasi`. Nothing has been pushed since you asked me
  not to.
- The copy takes 0.8 GB. Your C: drive is nearly full (about 3.4 GB free).

## What you get

- **The studio**: one scene that fills the window, with your things on a flat grid floor like Blender's. No bars, no tabs along the top, no
  tiled editors.
- **The project list** (button **Project**, bottom left): the scene and the files of your project folder in one tree,
  much like the file list of a code editor.
- **Six stages on the left**: Build, Sculpt, Paint, Light, Animate, Finish. Each puts its own tools on the bench at
  the bottom.
- **A card beside the thing you click**, with its size, material and a few switches. *More* makes it longer.
- **Direct handling**: drag a thing over the floor, turn it by its ring, stretch it by its dots, lift it by its arrow.
- **Space** finds anything, and the **right mouse button** shows what can be done with the thing under the pointer.
- **Day and night**, switched on the first page or under the eye at the bottom right.
- **The Workshop** (menu at the top left) opens the expert editors one at a time, the full settings, or the
  **classic layout**. A button there brings you back.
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
- **No request has been sent with a Claude API key.** That needs your key and costs money. With keys, the
  assistant was tested against a stand-in server.
- **Small local models are weak at this.** `llama3.2` (3B) calls the tools, but often with wrong details.
- **The expert editors, file dialogs and preferences keep their old shapes**, in our colours and type. Changing
  those needs a build.
- **Esc is the only way to stop a picture or film.** A script cannot stop the program's own render, so there is a
  note instead of a button.
- **The studio needs the 3D view.** If it cannot start, the plain screens of 1.0.0 appear instead.

## Decisions I made for you

- Newcomers first, keeping Blender's familiar shortcuts as the default, with a mouse-first option.
- The assistant is open at start, as you asked, and uses Claude Opus 5.6. Claude Opus 5.6 needs 30-day data
  retention on the account. It may take up to 150 steps for one request, which costs more than before on Claude.
- Built-in screens are replaced while the program runs, instead of editing Blender's files. If one of ours
  fails, the built-in one is shown.
- Light by default, an empty scene instead of the grey cube, and new films of 5 seconds instead of 10.
- The shapes, lamps and picture settings are my pick of what beginners need. Anything left out is in the Workshop.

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
.\run.ps1 -Exe <blender or aratasi exe> -Test test_studio_build.py -Window    # home, building, cards, handles
.\run.ps1 -Exe <blender or aratasi exe> -Test test_studio_stages.py -Window   # clay to a finished picture
.\run.ps1 -Exe <blender or aratasi exe> -Test test_studio_places.py -Window   # workshop, files, assistant
.\run.ps1 -Exe <blender or aratasi exe> -Test test_studio_more.py -Window -Width 1100 -Height 700
.\run.ps1 -Exe <blender or aratasi exe> -Test test_screens.py -Window   # the plain screens without the studio
.\run.ps1 -Exe <blender or aratasi exe> -Test test_sculpt.py -Window    # brush strokes and undo
```

`aratasi/tools/try.ps1 -Exe <Blender 5.2 program>` opens the repository's current scripts with their own settings.
`aratasi/tools/build_layout.py` rebuilds the six plain workspaces, `build_studio.py` the studio's.
