title: Light and colour of a film
for: mood through light, a plan of colours, and grading so that shots belong together
stage: LIGHT
words: moody, atmosphere, atmospheric, film noir, noir, colour grade, color grade, grading, colour grading, color grading, palette, colour palette, color palette, colour script, cinematic light, cinematic lighting, film look, warm look, cold look, contrast, low key, high key, volumetric, haze, god rays
tools: picture_effect, set_lighting, add_light
---
1. For each scene one word of feeling, and with it one main colour, one that answers it, and a neutral. Feeling changes, colours change with it: write this
   down as a row of colours over the film before you light anything.
2. Camera first, then light: light is made for the picture, not for the room.
3. Where does it come from? Every light has a reason one could point at: a window, a lamp, the moon, a fire. set_lighting with subject, or add_light beside the thing that glows.
4. Main light from the side, 30 to 60 degrees from the camera, never beside it. The side of the face turned away from the camera is the bright one.
5. How dark is the other side? Bright to dark 2 : 1 is friendly and light, 4 : 1 is drama, 8 : 1 or more is crime and fear. Change it by the weaker lamp.
6. Take the subject off the background: brighter before dark, or dark before bright, or a thin light from behind. Look at it in black and white (picture_effect LOOK
   BLACK_AND_WHITE, then remove it).
7. A spark in the eyes: a small lamp or a bright thing near the camera that they mirror.
8. Air: set_lighting fog 0.1 to 0.3 makes rays and depth. More hides the picture.

Warmth: candle 1900 K #FF9329, lamp 2900 K #FFB46B, sun low 3500 K #FFC58F, day 5600 K white, shade and dusk 8000 K #C7D8FF. Moonlight in films is blue and dim, with hard shadows.
Sunlight comes from a disc half a degree wide: hard shadows. A cloudy sky: none.

The finish, last of all: first make the shots equal in brightness and white, then give all of them one LOOK of 30 to 60 percent. GLOW 10 to 20, GRAIN 10 to 20, VIGNETTE 15 to 25.
Skin stays skin, whatever the look. One strong colour for the thing that matters, the rest holds back.

Faults: light from the front, so that a face is flat; all lamps equally strong; blue and orange everywhere; black without anything in it; each shot another look.
