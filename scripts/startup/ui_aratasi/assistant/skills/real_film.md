title: Real film and 3D together
for: things in a real video or photograph, green screen, a film on a television
stage: ANIMATE
words: real video, real film, footage, my video, this video, video i, into the video, in the video, photo background, into the photo, in this photo, green screen, greenscreen, chroma key, blue screen, cut out of the video, camera tracking, match move, compositing, augmented, television, on the television, on the tv, on the screen, this film, my film, .mp4, .mov
here: camera
tools: real_film
---
One tool does it: real_film. Never lay a film on a large plane by hand, and never guess how the camera moved.

Things into a film or photograph, in this order:
1. look at it: view REFERENCE with moments 6. Where is free ground? From which side does the sun come, and how long are shadows? Is it filmed from a
   standing person's eyes (camera_height 1.6), from the ground, or from the air? Does the camera stand still?
2. real_film INTO_FILM with file. Read the answer: how well it fits, where the ground is, where something already stands. If a size is known, such as a door
   0.9 m wide or tiles of 0.6 m, measure it with WHERE and two places at its foot; if it is wrong, call INTO_FILM again with known. If the ground is wrong or was not
   found, give ground: four places around free ground. For a camera that stands still, give horizon.
3. set_lighting DAY for hard shadows, OVERCAST for soft ones, NIGHT for a street at night. sun_from 0 is behind the camera, 90 on the right, -90 on the left, 180 in front of it.
   Indoors: SOFT or WINDOW.
4. WHERE with places tells the points of the ground on which things can stand. Put them there in their real size, z 0 at their feet.
5. What the film shows in front of them, such as a table, a wall or a car, needs a simple shape of the same size there: add_object, then STAND_IN.
6. look with view CAMERA at the first, middle and last frame. Do feet stay on the same spot of the ground? Do shadows fall like the real ones? Is the brightness alike?
   Correct sun_from, sun_height or brightness, not the film.
Then movement, effects and sounds as always. The film decides the length. set_camera and film are not possible in it.

Somebody before a green cloth: CUT_OUT with file, height in metres and location. They are flat: film them from the front, at the height of their eyes or chest, and do not go round them.
A film on a television, phone or wall: ON_SCREEN with file and names, one thing with a flat side.

What cannot be done: people in the film who walk in front of a thing made here do not hide it, and nothing can be taken out of a film.
