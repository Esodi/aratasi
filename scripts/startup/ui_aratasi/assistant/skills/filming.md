title: Filming
for: cameras that move, shots, cuts, and what is sharp
stage: ANIMATE
words: film, movie, shot, shots, scene cut, cutscene, camera move, camera movement, cinematic, orbit, dolly, zoom, pan, panning, tracking, follow, crane, drone, handheld, hand-held, vertigo, focus, blurred background, depth of field, trailer, clip, video, storyboard, angle, angles
here: camera, view, around, closer
tools: film
---
A film is a row of shots. Each call of film makes one, with a camera of its own; the next begins where it ends.

1. The story first: everything that moves has moved (act, travel, animate, simulate), so that you know at which frames what happens.
2. One call for each shot, with subject, framing, move and seconds. aratasi works out where the camera stands, keeps it off walls and
   the ground, and aims it. Give no location unless the person wants the camera at that very place.
3. Light after the cameras: set_lighting with subject sets its lamps for the place of the camera.
4. look with moments 6 through the CAMERA. Correct a shot by calling film again with its first_frame.

Which shot for what:
- Where are we: WIDE or VERY_WIDE, STAY, CRANE or a slow ORBIT, 3 to 5 s.
- What does somebody do: WHOLE or HALF, FOLLOW from behind, ALONGSIDE from the side, 2 to 4 s. The frames have to be those of the walk.
- What does somebody feel: PUSH_IN from SHOULDERS to FACE or EYES, slowly, 3 to 5 s, blur 40 to 60. small_motion ALIVE belongs to it.
- What does somebody see: a shot of the thing after the look at the face. Two people that talk: over and over between them, angle 30 for
  one and -30 for the other, place LEFT and RIGHT, so that they look at each other.
- A thing to be shown: ORBIT with degrees 360 and 8 s or more, pace STEADY for a loop.
- A shock: VERTIGO. A chase: shake 40 to 70 and short shots. Calm: no shake, long shots.

Rules that make it a film:
- One move in each shot, in one direction, and slow: a half circle takes 6 s. If the answer says it turns too fast, give it more seconds.
- From one shot to the next the framing or the angle changes clearly, by 30 degrees or more. A small change looks like a mistake.
- Stay on one side of the people: from angle 40 to angle -140 left and right are exchanged and nobody knows where they are.
- Lens 24 to 35 for places, 40 to 50 for people in a room, 85 for faces. aratasi chooses by framing.
- blur is for one face or thing. In a wide shot 0 to 20. focus_to takes the eye from one thing to another.

Read the answer: it says what hides the subject at which frames, and when a face is seen from behind. Put that right with another angle.
