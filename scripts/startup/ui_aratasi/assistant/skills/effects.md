title: Effects of films
for: things that break or explode, magic, energy, fireworks, vanishing, titles, the look of a film
stage: ANIMATE
words: effect, vfx, shatter, smash, break apart, breaks, explode, explosion, blow up, blast, bomb, sparks, firework, confetti, magic, spell, wizard, laser, beam, lightning bolt, energy, force field, shield, portal, teleport, aura, hologram, dissolve, disintegrate, vanish, disappear, appear out of, glow, title, subtitle, caption, credits, fade in, fade out, black and white, old film, cinematic, film grain, vignette
here: break, burst, crash, smoke, dust, flash
tools: effect
---
Two tools: effect for what happens in the scene, picture_effect for what is done to the finished picture. Never build pieces, flames, beams
or letters for a title by hand.

The order matters, because effects are made for the movement as it is:
1. Things, light and movement first: simulate FALL, animate, act, travel. Then the camera.
2. effect. If the movement is changed later, call effect again with the same kind and names: it takes the place of the old one.
3. Sounds: the answer names the call that fits, with its frame.
4. picture_effect last.

Breaking things (SHATTER):
- It falls and breaks: simulate FALL with names, then effect SHATTER with names. The moment it lands is found by itself.
- Something is thrown through a window, or somebody kicks a door in: let it move right through the thing with animate or act, then SHATTER with
  names, the thing that breaks, and by, what strikes. With reach only what is that near breaks out, and the rest stays in its frame.
- It bursts by itself: first_frame. at is where it is hit.
- stuff is found from the material: GLASS and CERAMIC make sharp pieces, WOOD long splinters, STONE lumps and dust. Give it if it is wrong.
- strength 20 falls apart, 60 is usual, 100 flies far. Something must be below, or the pieces fall for ever.

EXPLOSION: names are what is torn apart, or at a place. size is how far the fire reaches: a crate 2, a car 5, a house 15. Keep the camera at
least three times that away.

Magic and energy: a spell is mostly three effects one after the other: MAGIC around the hand or thing, BEAM, BOLT or ENERGY_BALL with thing as
its goal, then what it does there: SPARKS, SHATTER, DISSOLVE. One colour for one power. They show best in a dark scene: set_lighting NIGHT or SCARY.
Somebody teleports: DISSOLVE, then APPEAR for a second figure at the other place.

The picture: one LOOK for the whole film, VIGNETTE 30 and GRAIN 20 are enough. FADE_IN and FADE_OUT for beginning and end. SUBTITLES need speak.

Check with look: the frame it begins, a few frames later, and one second later, with moments 4 and view CAMERA. The answer of effect
tells what was measured; if pieces fall over an edge or the camera stands in the fire, mend that first.
