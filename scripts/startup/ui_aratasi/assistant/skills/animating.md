title: Animating
for: making things and cameras move
stage: ANIMATE
words: animat, make it move, moving, movement, bounc, spin, spinning, fly, flying, float, swing, jump, hop, hopping, walk, walking, rolling, falling, shake, shaking, waving, keyframe, loop, orbit, seconds, run, running, runs, walks, drive, driving, drives, dance, dancing, sit down, sits, stairs, chase, travel, ride
here: move, rotat, turn, roll, fall, slide, grow, open, close, wave
tools: animate
---
1. get_scene first. Animate the object that is there; do not add another one.
2. For a usual movement use animate with motion: BOUNCE, HOP, SPIN, SWING, FLOAT, SHAKE or GROW. Give times and seconds
   if the person said them. It fits the object by itself, and is complete after one call.
3. A person made with add_person: act. One call for each thing it does, in order: WALK to the chair, SIT on it, WAVE. Each begins
   where the last one ended. It finds its way, takes stairs and gets a skeleton by itself. Never move a person with animate.
4. A car, boat, plane, ball or animal that goes somewhere: travel with path. Name its wheels, so that they roll, and its other
   parts in together. A plane gets ground false and lean 30.
5. Falling, crashing, cloth, water, smoke, fire, rain: simulate. Do not pose what nature does by itself.
6. Anything else: animate with poses. 24 frames are one second. Give every pose the full location, also the numbers that do
   not change.

Make it look right:
- Distance: at least the size of the object, or nobody sees it.
- Above the floor: the z of the centre is never lower than half the height of an object that stands upright.
- Time: a step 0.5 s, a hop 0.6 s, a door 1 s, a slow turn 4 s, crossing a room 2 to 3 s.
- style: SMOOTH for living and heavy things, STEADY for wheels, belts and endless turns, BOUNCY for toys and signs.
- Rolling: a wheel turns 360 degrees for every 3.14 times its diameter it moves on.
- Loops: the last pose equals the first.
- A thing made of several objects, such as a chair: name the one in the middle and give all the others in together. They
  are tied to it where they are. Never tie them with a script, which makes them jump.
- Cameras that move, and cuts: film, one call for each shot. Do not animate a camera by hand.

Look at it with moments 6, and with focus on what moves: one picture shows whether feet stand, things touch and nothing
passes through anything. If a result has a WARNING, correct it with a second call. The person sees it played as soon as you finish.
