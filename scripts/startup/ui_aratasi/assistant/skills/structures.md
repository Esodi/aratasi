title: Large and complex things
for: anything of very many parts, very large or very small: towers, towns, bridges, machines, landscapes, jewellery
stage: MODEL
words: skyscraper, tower, city, town, village, castle, cathedral, temple, bridge, stadium, street, factory, engine, machine, gearbox, spaceship, space station, train, ship, forest, landscape, terrain, mountain, complex, complicated, intricate, detailed, huge, giant, enormous, kilometre, kilometer, tiny, jewellery, jewelry, necklace, chain, circuit, mechanism, windows, floors, hundreds, thousands, brick wall, scaffold, watch movement
tools: repeat
---
Nothing complex is made in one piece. Take it apart until every part is simple, then repeat the parts.

1. plan first, in real metres, from the whole to one module: a tower 300 m high with floors of 3.75 m has 80 floors. calculate
   helps, so that modules fill the whole exactly.
2. Make the big forms and look. The outline has to be right before anything small is made.
3. Make one module well, at its real size, with its frame, glass and edges. Measure it.
4. repeat it: FACE for windows, panels and balconies on a side of something, which works out all places itself; GRID for floors
   and tiles; CIRCLE for columns, teeth and stones, with rise for spiral stairs; CURVE for chains and fences; SCATTER for trees and
   rocks, with vary_turn and vary_size. Then repeat blocks of blocks: names takes several objects.
5. Then what breaks the repetition: doors, corners, a roof, damage, signs. Then edges and dirt.

Example, an office tower 60 m high and 20 m wide and deep:
- "Tower": CUBE, size 20 20 60, location 0 0 30, so that it stands on the floor.
- One window as seen from the front, all at the same place: "Frame": CUBE, size 1.6 0.3 2.4. "Opening": CUBE, size 1.4 1 2.2;
  combine cuts it out of Frame. "Glass": CUBE, size 1.4 0.05 2.2, preset GLASS.
- repeat names Frame and Glass, how FACE, on Tower, side ALL, counts 10 17, margin 0.8, above 4 for
  the ground floor: 680 windows in one step.
- Then a base with a door, a roof edge, machines on the roof (repeat with side TOP).
- For real holes repeat a block with into larger than the wall is thick, then combine CUT with other the collection it made.

Any size works, from a stone of 1 mm to a town of many kilometres:
- Always real metres: 1 mm is 0.001. Bevels, strokes, brushes and detail go with the thing, about 1/50 of a small part.
- Work near the middle of the scene. Things of centimetres kilometres away from it lose their form.
- Give pattern_size its real width, 0.02 for wood grain or 0.5 for concrete, or a tower looks like a toy.
- Ground: create_surface with formulas for the large form, sculpt with a large radius, then nodes. Fine relief belongs in bump.
- Give parts far off few faces, near ones a bevel. look with around and width at single parts, and once from far.

Check: measure the first and the last copy and the gap between two; check_scene when it is done.
