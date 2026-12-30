title: Lighting and pictures
for: light, camera, mood and the finished picture
stage: LIGHT
words: light, lamp, shadow, sun, evening, night, morning, mood, camera, angle, render, picture, photo, background, blur, brighter, darker, candle, neon, moonlight, silhouette, spotlight, lightning, police, flicker, day passes, time-lapse, timelapse
tools: set_lighting
---
Light in this order, looking after each step:
1. set_lighting as a base: SOFT, WINDOW or EVENING indoors. Outdoors DAY, MORNING, SUNSET, NIGHT or OVERCAST, which is sky and sun in
   one: there steps 2 and 3 fall away, and sun_height and sun_from do the work.
2. Key: one large AREA lamp, 45 degrees to the side and 45 degrees above, as far away as 3 to 4 times the size
   of the subject.
   Its power for a subject 1 m big, from 3 m: about 200 to 400 W. Twice the distance needs four times the power.
3. Fill from the other side, a quarter of the key. Rim from behind and above, half of the key, to lift the edge off the
   background.
The light of a film is ready in one call: set_lighting with subject, after the camera is placed. PORTRAIT flatters, DRAMATIC has one hard
side, SCARY comes from below, SILHOUETTE shows only the outline, NEON is pink and blue, STAGE a spotlight in the dark, CANDLELIGHT,
MOONLIGHT, BRIGHT for wares and advertisements. Then change single lamps with update_object and set_settings if needed.

Light that lives: move_light. FIRE at a fireplace, CANDLE, TV on a face in the dark, LIGHTNING with times, POLICE, FAULTY for an old
tube, FADE to switch on or off, FOLLOW for a spotlight on somebody. DAY_PASSES lets sun, dusk, stars and moon go over the sky.
Never more than three flashes a second. add_light with only lights one thing alone: a ring that sparkles, a face in the shade.

Large lamps make soft shadows, small ones hard. Warm key (#FFD9B0) with a cool fill (#B8CCFF) suits evenings; daylight is
SUN with strength 2 to 5, 30 to 60 degrees high.

Camera:
- 50 mm for rooms and groups, 85 mm for objects and faces, 24 to 35 mm for buildings.
- Eye height of whoever would look: 1.6 m in a room; for a small object, 15 to 30 degrees above it.
- The subject fills about two thirds of the picture, all of it inside, with some floor for its shadow.
- Blurred background, a camera that moves, several shots: film.

Look through the CAMERA: is the subject the brightest and clearest part? Is anything white without detail, or black? Is
there a shadow where it stands? Draft quality while you try things, good quality for the last picture.
