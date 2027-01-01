title: Modeling
for: building objects from shapes, with right sizes and parts that touch
stage: MODEL
words: model, build, make a, make an, make me, create, mug, cup, box, bevel, round the edge, hole, hollow, extrude, lighthouse, lamp post, toy, bottle, stool
tools: create_mesh, add_object
---
Ordinary furniture, rooms, houses, stairs, fences and lamps are ready: call furnish. People: add_person. Trees and rocks: grow.
Build by hand what those do not have, or what has a design of its own.

If the person attached a 3D model, plan from read_reference and measure with compare_model after each round, not only at the end.

Plan before the first shape:
1. Name the parts the real thing has. A chair: seat, back, four legs. A mug: body, inside, handle.
2. Write down real sizes in metres. Seat 0.45 high, 0.45 wide, 0.04 thick. Table 0.75 high. Door 2.0 x 0.9.
   Mug 0.09 high, 0.08 wide. Adult 1.75 high.
3. Stack the parts from the floor up, and work out each z:
   bottom of a part = top of the part it rests on (0 only for legs, feet, wheels and bases)
   z of its location = bottom + half its height

Example, a chair 0.85 high:
- 4 legs, size 0.04 0.04 0.41: bottom 0, so z 0.205, at x and y plus or minus 0.19. Their top is 0.41.
- Seat, size 0.45 0.45 0.04: rests on the legs, bottom 0.41, so z 0.43. Its top is 0.45.
- Back, size 0.45 0.03 0.40: thin in y because it stands upright. Rests on the seat, bottom 0.45, so z 0.65, at the
  rear edge, y 0.21.
A table is the same with other numbers: legs first, then the top on them, then what stands on the top.

Build:
- One add_object for each part, with name, size and location in the same call. Give plain names: "Seat", "Leg front left".
- Parts that belong together touch. If one is off, use place with mine MIN and theirs MAX in z to set it on another.
- Repeat evenly: four legs are mirrored in x and y at the same distance from the middle.
- Round things such as vases, bottles, bowls and lamps: create_surface from a profile.
- Rings, tubes, pipes, washers: add_object TORUS or CYLINDER with hole, the inside diameter. Stones, bolts or columns around
  something: make one, then repeat it with how CIRCLE, count and on.
- A hollow thing needs an inside: SOLIDIFY on an open shell, or a BOOLEAN with a smaller shape.
- Nothing real has razor edges: add_modifier BEVEL, width about 2 to 5 percent of the thinnest side, 2 to 3 segments.
- Smooth, swollen forms: SUBSURF with 2 levels, on a shape with evenly spread faces.
- Give each part a fitting material, so that wood, metal and cloth can be told apart.

Check:
- get_scene: does the bottom z of each part equal the top z of what carries it? Only the lowest parts have 0.
- look from CORNER and FRONT. Floating parts, gaps and wrong proportions are the usual faults: fix them, look again.
- check_scene with the name of a shape you edited by hand.
