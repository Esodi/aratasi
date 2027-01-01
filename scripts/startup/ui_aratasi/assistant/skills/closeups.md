---
title: Close-ups and small movements
for: faces that live, feelings, sweat, tears, moving hair, wind
stage: ANIMATE
words: close-up, closeup, micro, subtle, blink, blinking, wink, gaze, stare, glance, breathe, breathing, alive, idle, expression, emotion, smile, smiling, sad, angry, surprised, afraid, scared, nervous, tired, sweat, sweating, sweaty, tear, tears, cry, crying, weep, blush, blushing, hair, breeze, wind, windy, sway, flutter
here: face, eye, eyes, eyelid, brow, look, feel, feeling, calm
tools: small_motion
---
Small movements make a figure a living being. Use small_motion for them, on top of act; both can be called in any order.

1. The story first: act for walking, sitting, turning, pointing. A figure that only stands needs none.
2. small_motion ALIVE once for every figure from add_person that is seen for longer than a moment. It breathes, blinks, looks about,
   shifts its weight, and its hair swings. It stays alive when act goes on later.
3. What it feels: EXPRESSION with first_frame, one call for each change. Feelings change on something: a noise, a look, a word. Strength
   40 to 60 is how people look among others, 100 is seen from across the room.
4. Where it looks: GAZE with thing or at. Eyes go first, the head follows about 5 frames later with act LOOK at the same place.
   More than 30 degrees aside the head has to go along.
5. Skin: SWEAT with strength 30 (warm), 60 (hard work, fear), 100 (runs down). It takes seconds to come: begin it early, or give a
   first_frame long before the close-up. TEARS come after SAD, not with it. BLUSH takes about 2.5 seconds.
6. Hair: HAIR swings by itself after every turn of the head. It needs 12 mm or more; from 0.1 m on it is seen well. A quick turn and a
   stop show it best: act with poses, 6 to 10 frames for the turn.
7. Wind: WIND once for the whole scene, after the plants and people are there. 2 to 4 a mild day, 8 a windy one, 20 a storm. Flags,
   curtains and capes: simulate with CLOTH and the same wind.

The camera decides whether any of it is seen:
- Face: lens 85 to 100, 0.6 to 0.9 m away, at the height of the eyes. Eyes alone, or drops of sweat: 0.3 to 0.45 m.
- film with framing FACE or EYES places the camera by itself. For one picture, the answer of small_motion names a good place. Keep the light soft, with one lamp from the side or
  behind: drops and wet skin show by their glints.
- Do not use everything at once. One clear feeling and one small sign of it say more: a dry smile, one tear, one drop at the temple.

Look at it with moments 6 and width 0.35 on the face. Blinks last a fifth of a second: name the frame to see one.
