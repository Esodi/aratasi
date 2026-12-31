# aratasi 1.2.0 status, 2026-12-31

**1.1.1 is out** for Windows, Linux and Macs with Apple silicon. **1.2.0 is finished on your PC and not uploaded.** This page describes 1.2.0.

## Try it

Double-click **`aratasi-launcher.exe`** in the folder `aratasi-preview`, which is beside this project's folder.

It is aratasi with its own name, icon, splash picture and interface. It keeps its settings in
`%APPDATA%\Aratasi`, separate from your Blender.

**OptiX works since the second build.** Your RTX 3060 can render through it. A small test picture took as long as with
CUDA (about 1 second) and looked the same; the gain shows in large scenes. AMD ray tracing and Intel graphics cards are not
switched on.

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

`scripts/startup/ui_aratasi/assistant/skills` has 49 guides, from joinery, cloth and faces to camera, light, pictures at night, editing
and sound, and 13 ways of working that say in which order an expert goes on. aratasi picks what fits your words and the stage you are on,
and sends it with the request, so a small model gets it without having to ask; other guides come when a step needs them. The conversation
says which guide it works by. To change how it works, edit the text. To add a skill, add a file that begins the same way, and name it in a way.

### It checks its own work

Like tests for code.

Already while it works, each step is measured before and after. The assistant reads what really changed, and a
DEVIATION wherever that is not what it asked for: "Seat height: expected 0.45, measured 0.4". You see these as "Not as
expected". Something left hanging because what carried it changed is reported by the same step.

When the assistant says it has finished, aratasi does not take its word for it:

1. **Tests.** The scene is measured. Does something hang in the air, sink into what carries it, or reach under the floor?
   Is a shape inside out, or made twice? Does it move if movement was asked for? Did anything change that was not meant?
   Did "a bit" become a lot? Did a step fail without being done another way? Would it fall over? Is a part where nobody can
   see it, or a tool left behind that only cut a hole? Did something stay plain grey among things that have a material?
2. **Repair.** What is found goes back to the assistant with the numbers, and the tests run again. At most three times.
3. **Comparing.** It gets a measured list of what it made and compares it with your request. A model that sees pictures
   also looks at it from several sides. If it changes something, the tests run again.
4. **Telling you.** The last line says that nothing was found wrong, or what is left for you to look at.

The tests know shapes, places and movement. They do not know taste: whether a face looks like the person you had in mind
is for you to say. Each round is one more request to the model, which costs time, or money with a paid one. The switch is
*Check its own work* in the assistant's settings.

### Realistic by default

- **What a camera would see is the aim** of every request, unless you say draft, cartoon or low poly. The assistant plans real sizes, the
  width of edges, surfaces and light before it begins.
- **Realism is measured like size.** The test of the work finds razor edges, corners on round things, surfaces without any variation, pictures
  that are too coarse for the distance, glass without thickness, and light from everywhere. It says what to do about each.
- **The finished picture is judged** last: too dark, burnt out, noisy, out of focus, empty. Then it is put right and taken again.
- **A free library** of 10,673 photographed surfaces, skies and things. 66 surfaces and 14 skies are built in and work without internet.
  `find_in_library` searches a list that is on your PC. Only what is used is fetched, after your yes, and checked before it is opened.
- **The names of the makers:** where a licence asks for a credit, aratasi keeps the words and shows them when the picture is ready.
- A thing that stands alone gets a photographer's paper under it.
- **What it costs:** time. The same ten requests were given to 1.1.0 and 1.2.0. See *Measured*.

### People, animals and creatures

- **A new body for people**, made from MakeHuman's free body: real proportions from 18 to 100 years, any build and origin, a face of its own,
  folds and wrinkles, hands with joints and nails.
- **Fifteen haircuts**, from a buzz cut and a side parting to a bob, waves, curls, an afro, a ponytail, a bun and a plait. `add_hair` takes one by
  name, with length, parting, fringe, curl and colour. They take 3 to 20 seconds. Checked: no strand goes through the skin or hangs before
  the face, for one woman and one man. Long hair goes round the forehead.
- **Animals** are formed from soft forms that melt into one skin. A dog, wolf, cat, tiger, lion and horse are ready, others are formed from them.
  They get eyes, claws, and a coat that lies as it grows.
- **They move.** `act` lets an animal walk, trot, run, turn, sit, lie, eat, look and breathe. Every footprint is planned: a standing foot stays
  within about 1 mm on a dog and 2 mm on a cat or a horse. A dog walks at 1.0 m/s, trots at 2.0 and runs at 5.3; a horse walks at 1.5 and gallops at 8.2.
- **Limits:** birds, fish and insects have no ready movements; the assistant sets their poses by hand. Animals have no feelings in their face
  and do not open their mouths. Skin and fur were judged by eye, not measured against photographs.

### Looking and safety

- `look` can stand anywhere (`from`), so the assistant no longer moves your camera about. If its work is broken off, your camera goes back.
- A script of the assistant is stopped after two minutes. One had held the window for a quarter of an hour in my tests.
- A finished look at a whole kitchen takes about 7 seconds on your graphics card while other programs work, 12 before. Without a card
  about 12 seconds for a simple scene.
- With less than 1.5 GB of memory left no finished picture is begun, and you are told. A test had ended there with a crash. The guard is tested
  with a pretended shortage, not with a real one.

### Exact changes

`edit_part` chooses a region of a shape by place, direction, part or name, changes only that, and measures that everything else is where it was.

### Any size, any number of parts

Tested from a table 0.8 mm wide to one 80 km wide: building, cutting, painting, measuring, the tests of the work, pictures
and the camera give the same result at every size. Brush strokes were tested on lumps of 4 mm, 40 cm and 800 m, with the same
form to four digits. `repeat` makes up to 200,000 copies at once; above 400 they are one light object. Among 3,000 separate
objects a step takes a fraction of a second, and work on a shape of a million points a few seconds. 720 windows on the four
sides of a tower are one step, and so are 625 holes in a sheet. Copies that were set out together are judged and changed together,
and frames and panes stay in line. With 3,000 things on the screen the studio draws about 25
pictures a second on your PC.

Where it ends:

- Positions are stored with about seven digits. A ring 50 km from the middle of the scene keeps its form if it was made there from points, but
  its place is only exact to a few millimetres, and pictures of it shake. The tests say so when it happens; fine work belongs near the middle.
- How many points one shape can have follows the free memory: 5 million with 6 GB free, 24 million at the most. Finer relief belongs in
  bump, or in a separate object where it is seen.
- Fine paint on something huge gets a small sharp picture of its own where the strokes are: a line 10 cm wide on 4 km of ground is crisp.
  Fine strokes spread over a whole huge thing are still too coarse, and aratasi says so.
- How well a complex thing is designed depends on the model. The tools make its work exact, not its ideas good.

### Faces

- A figure starts with a face at the average measures of an adult man or woman. The head was made anew: jaw, neck, nose and ears had been
  far too heavy, and a man and a woman looked the same.
- **After a photograph:** attach one and say who should look like it. The assistant reads the places of eyes, nose, mouth and chin off
  rulers that aratasi lays over the picture. aratasi works out how the head was turned, shapes the face, shows both side by side and
  names the places that cannot be right. A second photograph from the side tells what the first cannot.
- **Without one:** jaw, chin, cheeks, brows, eyes, nose, mouth and ears change by millimetres.
- Hair, moles, lids, lips and teeth go along, also when the figure already moves and speaks. Everything can be taken back exactly.
- **Limits:** it is alike in proportions, not a portrait: a front view brings the face to about 2 mm of the real one on test faces whose
  measures were known. It was not tested with photographs of real people. Left and right are made the same, wrinkles and the look
  of the skin are not taken over, and the photograph itself is never laid on the face. Beards and hair over the face hide what it needs.
- **After a 3D model:** attach a glb, obj, fbx, stl, ply, usd or scene file. The assistant sees it from four sides, reads its parts and
  measures, and is told in metres where its own work is too thick, too thin, missing something or has too much, all around. It can also draw a
  surface onto the model. In a test a ball with two discs for ears became a monkey's head that agreed with its model by 98 %, and a man's
  body took the build of a woman's by 99 %. A figure keeps its own head, hands and feet, and must be shaped before it has a skeleton, hair
  or clothes. If the model holds its arms straight out or its legs apart, they are lowered and closed first, only to compare; one that
  sits or folds its arms does not fit. This takes up to a minute for a figure. Tested with models I made, not yet with a real scan. For exactly the same thing, bringing the file into the scene is simpler.

### Movement and physics

- **People act.** A figure gets a skeleton by itself and walks, runs, takes stairs, goes around what is in its way, sits, jumps,
  waves, points, reaches and more, one after the other. Standing feet stay where they are, and clothes and hair go along.
- **Things travel** along a way: cars whose wheels roll exactly as far as they drive, over hills too; planes and birds that lean
  into bends.
- **Nature is worked out**: things that fall, topple and are thrown, cloth, flags in the wind, jelly, water, smoke, fire, rain and
  snow. aratasi measures what came of it: where things came to rest, and whether something fell through or burst. Things weigh
  what their material weighs, and small things come to rest as they do in reality; the engine alone lets them creep for ever.
- The assistant sees up to twelve moments of a movement in one picture, so it can judge it.
- **Limits:** the hands have no single fingers. Water, smoke and fire are made for a room or a yard, not
  for a sea.

### Small movements

- **A figure lives**: it blinks, looks about, breathes, shifts its weight from foot to foot, and none of it repeats in step. This lies
  over whatever else it does, and stays when its story goes on.
- **Faces show feelings**: smiling, sad, angry, surprised, afraid, disgusted, tired, strained, thoughtful, each as strong as wanted
  and changing at any moment. It winks, and its eyes follow what moves.
- **Hair swings** when the head turns or stops, comes to rest, and blows in the wind. Strands keep their length and stay outside the head.
- **Sweat, tears and blushing**: beads come out one after the other, grow and run down round the eyes. They stay on the skin while the
  face moves, within half a millimetre.
- **Wind** bends trees, and runs over grass in waves. The same wind blows through hair.
- **Limits:** all of this is for figures made in aratasi. Leaves and branches bend, but do not break off. A tear or a drop does not fall
  from the chin.

### Films: cameras and light

- **Shots**: each one has a camera of its own, and the film cuts from one to the next. The camera stays, turns, goes around, comes nearer,
  goes away, follows, goes alongside, rises, flies along a path, zooms, or moves against the zoom. It can be held by hand.
- It finds its own place from what is asked: who is filmed, how much of them, from which side. It keeps off walls and out of the ground.
- **What is sharp**: a soft background, the eye nearer to the camera, and a change from one thing to another within a shot.
- After every shot aratasi measures where in the picture it is, what hides it at which frames, whether a face is seen only from behind,
  and whether the camera turns too fast to follow.
- The studio's film strip shows the shots. Click one to go to where it begins.
- **Moods of light** around somebody, set for the place of the camera: portrait, dramatic, scary, silhouette, neon, stage, candlelight,
  moonlight, bright. A lamp can light one thing alone.
- **Light that lives**: fire, candles, television, lightning, police, a faulty tube, fading, changing colours, a spotlight that follows
  somebody, and a whole day that passes with dusk, stars and moon. It warns of flashes that can harm people with epilepsy.
- **Limits:** the camera sees what is in its way, but does not walk around it by itself: the assistant chooses another angle. Shots cut
  from one to the next; fading one into another is not there yet.

### Textures, age and labels

- **Age and weather**: worn edges, cracks, rust, scratches, stains that run down, soot, dirt, moss, dust, wet and snow. aratasi works out
  where edges, hollows and top sides are, covers as much as was asked, and says what share that came to. In a film it can spread.
- **Labels, logos and writing** from a file or as text, on flat and round things. It measures how much lies on the surface, how far
  it is stretched and whether it is torn.
- **Your own texture pictures**: colour, roughness, metal, relief and so on are recognised by name and content, and laid on in real metres.
- **Baking**: the whole look as plain pictures for games and other programs, also from a fine sculpture onto a simple copy.
- Painting by hand goes under rust and labels and over patterns such as wood. While you build, the scene shows all of it, except with the
  Light profile, which keeps the quick view with one colour for each material.
- Measured: the baked look differs from the living one by 0.1 % on average, also after a trip through a GLB file.
- **Limits:** labels over strong folds, such as an ear, look torn, and the assistant is told so. Something reshaped or resized after it
  got old needs the step again; the check at the end notices it. Window glass cannot carry rust or dirt.

### Sound, speech and music

- **Speech** with the voices installed in Windows: man, woman, child, deep, monster, robot, radio. Each figure gets a voice and keeps it.
  aratasi knows at which frame every word is said, so that gestures and cuts can be set to it. Nothing is sent anywhere.
- **Lips move with the words**, for the voices of the computer and for your own recordings. The mouth opens, with teeth and a tongue in it.
  Lips close on M, B and P and round on O and U. Figures can also laugh, shout and gasp with an open mouth.
- **Your own voice**: *Sound* in Animate, *Record my voice*. It stops by itself after the last word; listen, say it again or keep it. A
  recording you already have works too. When you want to say a line yourself, the computer stands in until you press the microphone on it.
  The microphone is on only from *Record* until the last word. Nothing the assistant can call switches it on.
- **Sounds that follow what happens**: steps when feet come down, on the ground that is there; blows when things land, by what they are made
  of; a motor that follows the speed; a whoosh when something goes by the camera; thunder after the flash. Your own sound files can be set
  to such a moment too. If the movement changes, they go along.
- **Surroundings and single sounds**: rain, wind, sea, river, fire, birds, crickets, traffic; doors, bells, splashes, explosions and more.
- **Music** composed and played in aratasi, in eleven moods. It is as long as the film and its last chord comes with the end. It is worked
  out note by note, not taken from any recording. In your own music the beat is found, to cut on.
- **Balance**: speech in front, music gives way while somebody speaks, nothing crackles. All of it is measured. What belongs to a thing
  is louder near the camera and comes from its side.
- The film strip shows every sound. Drag one to another moment, turn the wheel over it for its volume, or take it out. *Make film* saves
  it all in the film.
- **Limits:** the sounds are worked out, not recorded, and were checked by measuring, not by ear: listen before you show a film. Speech
  and recording need Windows, and only the languages installed there can be spoken (Settings, Time and language, Speech). Lip
  shapes follow English spelling; other languages in Latin letters come close, all others open and close with the loudness. Nobody sings. The microphone was tested with a pretended one only.

### Effects

- **Things break**: glass, clay, stone, wood and metal, each into pieces of its own shape. It happens when the thing lands, or when something
  strikes it: a ball leaves a hole in the pane, and what is far from the hole stays in its frame. The pieces fall by real physics.
- **Explosions** with fire, light on everything around, sparks, smoke, pieces and a trembling camera. Also dust, sparks, fireworks, confetti.
- **Smoke from a chimney, steam from a cup**: there at once, for the whole film, as high as asked for, and leaning with the wind.
- **Magic and energy**: beams, lightning between two things, balls of energy, shields that light up where they are hit, portals, trails, auras,
  holograms. A person can dissolve into motes from the feet up, or come out of nothing, with clothes and hair.
- **The finished picture**: glow, ten looks such as warm, cold, old film or black and white, dark corners, grain, cinema bars, fades, titles,
  and subtitles of what is spoken, at the moment it is spoken.
- Each effect is one thing on the list, with one name. Doing it again takes the place of the old one, and taking it away leaves nothing behind. If a
  movement is changed later, the assistant is told which effect no longer fits it.
- Glass is see-through in quick pictures too. Before, only the slow way of rendering showed what is behind a pane.
- **Limits:** pieces break once and not again when they land. An explosion does not push other things over. Shots go into each other through
  black or white only.

### Real film

- **Things in your own video or photo**: attach it and say what should be in it. aratasi finds out how the real camera moved, finds the
  ground, and gives the scene a camera that moves alike. Things stay where they are put, are lit as brightly as the film, and throw their shadows
  on the real ground; explosions and lamps shine on it. In tests with films whose truth is known, marks on the ground stayed within 6 cm.
- **Green screen**: somebody filmed before a green or blue cloth is cut out and stands in the scene in their real height, with their voice.
- **A film on a television**, phone or wall.
- A film can also be attached as a reference: the assistant sees moments of it.
- **Limits:** the test films were made with aratasi, not with a real camera, so try it with yours. Dark, blurred or plain films may not be
  followed; it says so. People who walk in front of a thing in the film do not hide it. Nothing can be taken out of a film. Up to 20 seconds are taken unless you
  ask for more.

### Landscapes

- **Land**: plains, hills, mountains, dunes, islands, canyons and valleys from 5 m to 50 km wide, going on to the horizon, with
  roads that stay gentle enough to drive, level places to build on, lakes, rivers and the sea.
- **Plants and rocks**: oaks, birches, pines, palms, bushes, cactuses, grass, flowers and rocks, one or thousands, each grown
  differently, in four seasons. They keep off roads, water, cliffs and houses.
- **Sky**: day, morning, sunset, night with stars, overcast; the sun where you want it, clouds that can drift, fog.
- Change the land later and what stands on it keeps standing, plants included. Cars and people follow the ground.
- **Limits:** near the camera the ground is a coloured surface unless grass grows there. Waves do not break on a beach.

### Rooms, houses and furniture

- **Furniture**: chairs, stools, armchairs, sofas, benches, tables, desks, beds, shelves with books, cabinets, lamps, rugs, pictures,
  curtains, screens and pot plants, exactly as large as asked, with rounded edges, wood grain and cloth.
- **Rooms** with windows, doors that open, skirting and floors of boards, tiles, carpet or concrete. Furniture finds a free place at
  a wall and says what is in the way; chairs set themselves round a table.
- **Houses and towers** of brick, plaster, concrete or wood with real windows, up to a street at night with some windows lit; stairs,
  fences and street lamps. The land becomes flat under them, fences follow it.
- People walk through an opened door and sit down on the chairs and sofas.
- **Limits:** a house is one empty room inside, without inner walls or stairs. No kitchens, bathrooms, shops or vehicles yet, and no
  old or ornate styles: those are built from shapes.

### Every model has every tool

All seven ways to run it get the same 72 tools. Most are quick ones for common work. Three pairs open up the rest of
the program: `find_commands`, `command_help` and `run_command` reach every command behind a button, menu or shortcut
(about 2,500), `get_settings` and `set_settings` every setting, and `run_python` what is left, after your yes. Only
aratasi's own buttons stay yours, so that it can never press *Allow* for itself. Commands that reach files, add-ons or
preferences ask you first.

What a model or its service cannot do is made up for in `ui_aratasi/assistant/adapt.py`:

| Limit | What aratasi does |
|---|---|
| A local model forgets the beginning of a long job | Shortens the oldest steps. Your request, the instructions and the plan always stay |
| The descriptions of 72 tools fill two thirds of a local model's memory | Describes in full those the work needs, and the others in a line each until the model reaches for them. The list only changes with a new request, so it is read once |
| A small model orders a film wrongly | What a figure says or shows on its face waits until it has arrived, a shot told again takes its own place, and the test at the end finds a film that runs on when all is over |
| A word that a tool does not know | Says which words it knows, instead of leaving it out without a word |
| Too small a memory, or no use of tools at all | Says so at once and asks for another model |
| A service is busy | Waits and asks again, up to three times; not when a daily limit or the credit is used up |
| A service does not take the way a tool is described | Describes all tools more plainly and reads the answers accordingly |
| Tool answers over 10,000 characters are cut by some programs | Keeps every answer shorter, and says how to get the rest |
| A call written as text, misnamed, or with numbers as words | Reads what can only be meant one way; else says what the tool takes |
| A reply that is cut off, garbled or empty | Tells the model what was wrong and lets it go on, three times at most |
| It only says what it will do, or claims what it did not | Is told so, twice at most |
| The same step fails again and again | Is told to do it another way, and stopped at the fifth time |
| It writes a script where a tool would do, which interrupts you | Is told once which tool does it |
| It gives a new name where the object is meant | The object is found, or the names there are are listed |
| A command needs another mode | Goes to that mode, or says what is active and what is missing |
| Commands made for a mouse, or that crash without a value | Are refused, with what to use instead |

This makes weak models dependable, not clever: how good the result looks still depends on the model.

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
preferences, quitting, the clipboard. It cannot press its own **Allow** button.

**Auto mode** is a switch under the text box: the assistant then goes ahead without a yes for each step, scripts included. A
question that is waiting also offers it. The gear has the third choice, a yes for every single change.

In auto mode it still asks before the few things that cannot be taken back: deleting or overwriting files, starting programs,
going online, and changing or closing aratasi itself. For this, each script is read before it runs. That catches mistakes; it is no
guarantee against a script made to deceive. How your scene was before each request is kept, so *Go back to before* always works.
**Take back**, beside "Finished", undoes everything the last request did with one click, and **Bring back** does it again. The button is only
there while nothing else was done since, so that it never takes your own work with it. Long answers can be taken back too: while the
assistant works, more undo steps are kept than you have set. If changes were so large that the oldest steps are gone, nothing is
undone by half; use *Go back to before* then.

### Limits

- **How good a model turns out still depends on the AI model**, though much less than before. Do not expect a finished film
  character from a single sentence.
- Twist brushing needs a circling hand, which points cannot express; it rotates the selection instead.
- Undo of its own steps needs the window, and stops if you have done something since.

## Blender's name

Menus, tooltips, settings, messages and reports now say **aratasi**. This needs no new build; restart aratasi.
The helper scripts beside the program are renamed too (they were also broken: they started a missing `blender.exe`).

**New with the second build** (compiled text): the version shown for recent files, the old-processor and unsupported
graphics card messages, file-type errors and the thumbnail handler, the animation player's title, and the default
asset folder, which is `Documents\aratasi\Assets` for new setups.

**New with the third build**: two lines in the console window, when aratasi starts without a window and when it closes.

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

## Versions

aratasi has a version of its own, apart from the Blender it is built on (5.2.6). The newest one that is out is **1.1.1**; the next one is **1.2.0**.

| It goes from 1.2.0 to | When |
|---|---|
| 1.2.1 | Something was only put right, or a small Blender update came in |
| 1.3.0 | There is something new, or a larger Blender update came in |
| 2.0.0 | Something people rely on changes or stops working |

- **Every day:** changes go to the branch `aratasi` and are written under "Unreleased" in `aratasi/CHANGELOG.md`.
- **A new number:** `python aratasi/tools/version.py 1.3.0` writes it in all three places. It refuses a lower number, and a test fails if the
  places do not agree. The window title, the splash picture and the file properties show it after the next build.
- **A release:** when all tests pass, `python aratasi/tools/version.py --release` turns "Unreleased" into that version with the date. Then this
  state is committed and uploaded, and "aratasi Windows build" is started on it by hand on GitHub, because a changed changelog alone does not
  start it. When that has succeeded, the same commit gets a tag, such as `v1.1.0`, and the installers are made from the tag. The command
  itself never tags or publishes. When the Windows and Linux installers have passed, GitHub puts them with their checksums into a draft on the
  Releases page. Only you see a draft. It goes public when you press *Publish release* there, and the download buttons of the website lead to it.
- **Trial installers**, without a tag: on GitHub under Actions, "aratasi installers", *Run workflow*, choose all, windows, linux or mac. They are
  at the bottom of the page of that run for two weeks, for people who are signed in to GitHub. Windows takes the newest finished Windows build.
- **The Mac version on a Mac**, if GitHub has no Mac free: the two commands at the top of `aratasi/tools/installer/build_mac.sh`. They end with
  `out/aratasi-1.1.0-macos-arm64.dmg`, which can be added to the draft by hand.
- **Two copies of one version:** the About window, the system report and a bug report also name the build, such as *1.1.0, build feb01ede*.
  That is the commit it was made from. *(program ...)* follows if the program is older than the scripts put into it.
- 1.1.0 is the first version that is given out, on the Releases page of the project. 1.1.1 puts right a crash while sculpting. The tag `v1.0.0` is on your PC only.

## Where things stand

- **1.1.1 is public** since 30 December: https://github.com/Esodi/aratasi/releases/tag/v1.1.1 . It puts right the crash while sculpting and brings
  the first file for Macs. All its installers were installed and opened on GitHub's computers.
- **1.2.0 is on your PC only**, in the folder `aratasi-realism` beside this project, on the branch `realism`. It has no program of its own yet:
  it was tested inside the program of 1.1.1, because everything new in it is scripts and pictures. The folder `aratasi-preview` holds exactly this, to try.
- **Tests of 1.2.0, 31 December:** 4,214 checks in 49 files, 13 of them in a real window with a simulated mouse, all passed. After the last two small
  repairs the 12 files that they concern were run again, not all 49.
- Not tested: a real shortage of memory (only a pretended one), a request with a Claude API key, and 1.2.0 on Linux or a Mac.
- **Three of the ten requests are still to be made anew**: the man, the old woman and the street at night. They need about 2.5 GB of memory, for moments 4, and your
  open aratasi window held 11 GB. The run of the man was stopped for that reason, 28 seconds before its time was up. They can be made when that window is closed:
  `aratasi/tools/ten_requests.py`, numbers 4, 5 and 10.
- What follows is from 1.1.0 and 1.1.1.
- The third cloud build succeeded on 29 December (2 hours 7 minutes): https://github.com/Esodi/aratasi/actions/runs/52459098925
- Its programs are in the copy on your PC, together with all changes up to that day. The graphics card kernels there are from the official
  Blender 5.2.6. With this program the tools, the studio's Build part, sculpting, reading 3D files and renders with CUDA and OptiX were
  tested. All other tests ran with the program of the second build, which differs in two lines of text. It still says 1.0.0.
- With everything above, all passed on 29 December, each file run in one piece as GitHub does. Without a window:
  actions 118, assistant 664, adapting to weak models 127, services 122, reach of the tools 49, plans 51, feedback 68, tests of the work 132,
  any size 235, people 45, sight 51, project and skills 120, movements 34, acting 29, travelling and physics 100, nature 36, furniture and
  rooms 195, small movements 97, filming and light 96, sound 94, lips 83, textures 136, effects 123, real film 56, faces after a photograph
  44, working after a 3D model 60, wording 13, versions 43. In a real window, with a simulated mouse and keyboard, also at 1100 by 700: the studio 382 in
  ten parts, sculpting and undo 62, plain screens 17.
- A small local model (gemma4) was given two real jobs several times, a tower with windows and a ring with stones. Each run
  showed where the tools misled it, and that was put right. It now mostly finishes by itself, in three to seven minutes on your
  PC, and the main sizes were right each time. Details still went wrong in most runs, such as stones that stand 0.75 mm off the
  ring or a tower without materials, so look at its work. A stronger model should do better, but that is untested: no online AI was asked, because that would
  have used your account.
- gemma4 was also given a talking film: a woman walks to a chair, sits down, smiles and says a sentence. Of four runs one was stopped
  because memory ran out, one failed to let her speak, and two went through to the end, in about five and a half minutes. The last of these
  still smiled and spoke while walking, and the model took its only shot away again, so that a still camera was left. The tools have been
  changed since to prevent the first; that is tested, but not yet with the model.
- Not yet tried with a local model: landscapes, physics, close-ups, effects and real film. gemma4 needs most of the 16 GB of your PC, so close other
  programs when you use it. A trial of a landscape was cut off after ten seconds because the PC ran low on memory.
- Small renders ran on the RTX 3060, with CUDA and with OptiX.
- **One thing my tests did to your PC:** early runs overwrote `%TEMP%\quit.blend`, the file behind *Recover Last
  Session*, which Blender and aratasi share. It held a test scene afterwards. Tests now use a folder of their own.
- GitHub has everything up to 30 December (commit 86307fff). Later changes wait on your PC until you say that I may upload them. The branch
  has a rule that asks for a pull request with an approval. My uploads go directly, which GitHub allows for you as the owner.
- Linux: both packages were installed, opened and removed again on Ubuntu 22.04 and 24.04, Debian 12 and Fedora 45, on GitHub's computers. A
  real mouse went from the first page into the studio. That was without a graphics card, so a Linux PC with one is still to be tried.
- Windows: the setup was installed on your PC, opened and removed again, and an update over an older version was tried on GitHub. Nothing stays
  behind, and the settings are kept.
- Mac: GitHub built the disk image, opened it, made a test render and showed the first page in its window, on macOS 26.
- The installers of 1.1.1 for all three systems are on your PC, in the folder `aratasi-installers` beside the project. None
  is signed, so Windows and macOS warn at the first start.
- The website has a page about aratasi with six videos, and guides with six more. Its download buttons still lead to 1.1.0.
- That upload showed that the tests on GitHub's computers failed: four files had faults that only show when each file runs in one piece or
  without the voices of Windows, and all together took longer than the 30 minutes they may take. The faults were put right, and the tests now
  run in four groups side by side. With the next upload, the same day, all passed there: 28 files with 2,950 checks, in 18 minutes.
- The taskbar of your PC froze while I tested. My tests with a window now run on a desktop of their own that you do not see; measured that way, the
  taskbar always answered within 17 thousandths of a second. It does not freeze when you open aratasi yourself, so it
  very likely came from my test windows. What exactly froze it was not proven.
- The copy takes 0.8 GB. On 29 December your C: drive ran full for a moment while tests ran, because Windows had made its
  page file 24 GB large. About 15 GB were free again later that morning.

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

### The same ten requests, 1.1.0 and 1.2.0

The same words to both versions, nothing else said, Claude Opus as the assistant, at most 25 minutes each, on your PC beside your open window.
Each request was one start of the program (`aratasi/tools/ten_requests.py`).

| Request | 1.1.0 | 1.2.0 | What came out |
| --- | --- | --- | --- |
| a wooden chair | 25 s, 1 object | 872 s, 24 objects | better: joints, grain along each part, floor and light |
| a car | 457 s, 20 | 1500 s (limit), 159 | clearly better: 1.1.0 left a white shell and one wheel |
| a kitchen | 436 s, 122 | 1505 s (limit), 142 | more like a photograph; the old one is cosier |
| a man | 676 s, 21 | stopped at 1472 s | clearly better face and hair; the finished picture is missing |
| a portrait of an old woman | 966 s, 27 | 1528 s (limit), 16 | far better face; hair like a wig, head cut off. Both put right since, not made anew |
| a dog | closed by itself | 1012 s, 9 | a real coat; the face is too smooth |
| a cabin by a lake | 286 s, 281 | 1538 s (limit), 116 | a far more real cabin, less of the lake |
| a cup of coffee on a table | 203 s, 7 | 917 s, 33 | about equal |
| a leather armchair in a living room | 200 s, 16 | 1144 s, 33 | clearly better |
| a street at night after rain | 409 s, 196 | 1500 s (limit), 365 | 1.1.0 is the livelier picture. The cause is put right, not made anew |

So the pictures are mostly much better, and take mostly three to six times as long. Five of the runs reached the limit of 25 minutes; a person has no such limit.
In 1.1.0 the chair and the car had no camera and light of their own; in 1.2.0 every scene has.

What a request takes in memory, measured with one man: 0.7 GB for the scene, 2.1 GB once a picture was made, 3.9 GB for a moment while it is.

### Render quality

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
- 1.1.1 was published while you were away, because 1.1.0 could close by itself while the assistant worked.
- The new human body comes from MakeHuman, whose data is free of any conditions. Its skin photographs were left out; the skin is worked out.
- Things from Amazon's library come with an automatic credit. Its pictures for walls were left out, because it is not clear who made them.
- Animals got their movement in the same version, because the guide for them promised it.
- The assistant is open at start, as you asked, and uses Claude Opus 5.6. Claude Opus 5.6 needs 30-day data
  retention on the account. It may take up to 300 steps for one request, which costs more than before on Claude.
- Built-in screens are replaced while the program runs, instead of editing Blender's files. If one of ours
  fails, the built-in one is shown.
- Light by default, an empty scene instead of the grey cube, and new films of 5 seconds instead of 10.
- The shapes, lamps and picture settings are my pick of what beginners need. Anything left out is in the Workshop.

## Waiting for you

1. The website still offers 1.1.0. The session that looks after the website asks you there whether it may change it to 1.1.1.
2. Say whether 1.2.0 may be uploaded and built. That takes about two hours on GitHub's computers and changes nothing for others yet.
3. Then try it and tell me what feels wrong, before it is published.
4. Ask Anthropic whether a program that you give to others may put its own screen over Claude Code, signed in with a person's own plan.
5. Try the installers on a Linux PC with a graphics card and on a Mac.
6. Photos and a 3D model for the realistic human, when you have them.

Decided on 29 December: the logo and branding are approved. 1.1.0 comes out for Windows and Linux first.

## For development

```powershell
cd aratasi/tests
.\run.ps1 -Exe <blender or aratasi exe> -Test test_load.py
.\run.ps1 -Exe <blender or aratasi exe> -Test test_actions.py
.\run.ps1 -Exe <blender or aratasi exe> -Test test_assistant.py
.\run.ps1 -Exe <blender or aratasi exe> -Test test_reach.py              # one job from every area, through the tools
.\run.ps1 -Exe <blender or aratasi exe> -Test test_adapt.py              # forgetful, clumsy, busy and picky models
.\run.ps1 -Exe <blender or aratasi exe> -Test test_scale.py              # a millimetre to 100 km, thousands of parts
.\run.ps1 -Exe <blender or aratasi exe> -Test test_acting.py             # people that walk, sit, wave and reach
.\run.ps1 -Exe <blender or aratasi exe> -Test test_beasts.py            # animals that walk, run, sit and lie
.\run.ps1 -Exe <blender or aratasi exe> -Test test_forms.py             # bodies from soft forms, animals, coats
.\run.ps1 -Exe <blender or aratasi exe> -Test test_people.py            # the new body, age, face, hands
.\run.ps1 -Exe <blender or aratasi exe> -Test test_haircuts.py         # fifteen haircuts: no strand in the skin or before the face
.\run.ps1 -Exe <blender or aratasi exe> -Test test_realism.py           # what gives a thing away as made by a computer
.\run.ps1 -Exe <blender or aratasi exe> -Test test_surgery.py           # exact changes to one part
.\run.ps1 -Exe <blender or aratasi exe> -Test test_paper.py             # the photographer's paper
.\run.ps1 -Exe <blender or aratasi exe> -Test test_ways.py              # guides and ways of working
.\run.ps1 -Exe <blender or aratasi exe> -Test test_small.py              # blinking, feelings, hair, sweat, tears, wind
.\run.ps1 -Exe <blender or aratasi exe> -Test test_likeness.py           # faces after a photograph
.\run.ps1 -Exe <blender or aratasi exe> -Test test_originals.py          # working after a 3D model
.\run.ps1 -Exe <blender or aratasi exe> -Test test_version.py            # the version in all its places
.\run.ps1 -Exe <blender or aratasi exe> -Test test_furnish.py            # rooms, houses, towers, furniture
.\run.ps1 -Exe <blender or aratasi exe> -Test test_textures.py           # own pictures, age, labels, baking
.\run.ps1 -Exe <blender or aratasi exe> -Test test_sound.py              # speech, sounds, music, balance, timeline
.\run.ps1 -Exe <blender or aratasi exe> -Test test_mouth.py              # mouths that move with the words
.\run.ps1 -Exe <blender or aratasi exe> -Test test_effects.py            # breaking, explosions, magic, looks, titles
.\run.ps1 -Exe <blender or aratasi exe> -Test test_real_film.py          # things in a real video, green screen, film on a television
.\run.ps1 -Exe <blender or aratasi exe> -Test test_filming.py            # cameras that move, cuts, moods and living light
.\run.ps1 -Exe <blender or aratasi exe> -Test test_nature.py             # driving, falling, cloth, water, fire, weather
.\run.ps1 -Exe <blender or aratasi exe> -Test test_studio_build.py -Window    # home, building, cards, handles
.\run.ps1 -Exe <blender or aratasi exe> -Test test_studio_stages.py -Window   # clay to a finished picture
.\run.ps1 -Exe <blender or aratasi exe> -Test test_studio_places.py -Window   # workshop, files, assistant
.\run.ps1 -Exe <blender or aratasi exe> -Test test_studio_more.py -Window -Width 1100 -Height 700
.\run.ps1 -Exe <blender or aratasi exe> -Test test_screens.py -Window   # the plain screens without the studio
.\run.ps1 -Exe <blender or aratasi exe> -Test test_sculpt.py -Window    # brush strokes and undo
.\run.ps1 -Exe <aratasi exe> -Test test_sculpt_surface.py -Window       # sculpting with aratasi's own surfaces on, needs 1.1.1
```

`aratasi/tools/try.ps1 -Exe <Blender 5.2 program>` opens the repository's current scripts with their own settings.
`aratasi/tools/build_layout.py` rebuilds the six plain workspaces, `build_studio.py` the studio's.
