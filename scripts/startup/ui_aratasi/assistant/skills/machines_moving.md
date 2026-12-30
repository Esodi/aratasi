title: Vehicles and machines in movement
for: cars, trains, planes, robots, gears, doors and mechanisms that move as they really do
stage: ANIMATE
words: car chase, driving, drift, brakes, braking, accelerat, wheels turn, engine runs, gears turn, piston, robot arm, crane lifts, conveyor, mechanism, machine works, clockwork, takes off, landing, helicopter, rocket launch, train passes, transform, assembly, exploded view, how it works
tools: travel, animate
---
1. Real size first, wheels as things of their own with their middle at the axle. measure their diameter.
2. travel moves it: path, seconds, wheels, together. Wheels turn as far as they roll. Speeds: town 10 to 14 m/s, country road 25, a train 30 to 80, walking robot 1.
3. Nobody starts at full speed. From 0 to 14 m/s an ordinary car takes 4 to 5 s, a strong one 2 to 3; hard braking from there takes 1.5 to 2 s and 11 m.
   Let the way begin and end with short distances, style SMOOTH; STEADY only for something that passes by.
4. The body answers: the nose rises when starting, dives when braking, 1 to 2 degrees; it leans outwards in a bend, 2 to 4 degrees. It follows the wheels by 3 to 6 frames,
   goes past and settles in one or two swings of about 16 to 24 frames. Lorries slower, sports cars hardly at all. animate the body with poses on top of it.
5. Bends: slower before, faster after. A town corner has 8 to 12 m radius, at 5 to 7 m/s.
6. Around it: dust or spray behind the wheels (effect PUFF, SMOKE), brake lights with move_light FADE, add_sound ENGINE.

Machines: motors turn evenly (STEADY), cylinders ease at both ends, stops are hard with a small shake of 2 to 4 frames. Two gears: speeds are to each other as the
teeth of the other one, and they turn the opposite way. calculate it, and check that teeth meet at two frames.
Robots: one joint after the other, straight and exact, a pause between movements. Doors: 1 s, with a push at first and a soft end.
Taking something apart to show it: every part goes straight along the way it is put in, the outer ones first, 12 to 20 frames each, the next beginning 3 to 6 later.

Aeroplanes lift off at 70 to 80 m/s after 25 to 40 s; helicopters tip forward before they go; a rocket is slow in its first 3 seconds.
A camera that stands still while it passes, or drives along, shows speed. Things near the road rush by: give the way posts, trees, a kerb.

Check with moments 8: do wheels touch the ground everywhere, does the front look where it goes, does nothing jump between two pictures?
