title: Hard, machined forms
for: machines, devices, weapons, armour, housings: flat and round parts with cuts, seams and screws
words: hard surface, machined, mechanical, gun, pistol, rifle, armour, armor, console, gadget, device, housing, panel, robot, mech, drone, spaceship, sci-fi
tools: combine
---
Two ways, choose for each part:
- Flat parts with many cuts: simple solids, combine CUT for what is taken away, BEVEL at the end.
- Flowing skins (car body, helmet, mouse): few points, MIRROR, SUBSURF with 2 levels. Cut nothing before the skin is right.

Order:
1. One known measure fixes all others. Large masses first; their outline alone must say what it is.
2. Second size: steps, recesses, handles, vents. A step is 2 to 5 percent of the part deep, or it is not seen.
3. Cuts: other goes right through, never ends level with the surface. Holes with 32 sides for a button, 64 for a cup, 96 if it fills the picture.
4. Edges: BEVEL, 3 segments, after the cuts. Small parts 0.001 to 0.002, what one holds 0.002 to 0.005, large machines 0.01 to 0.02.
   Every step has to be wider than two bevels. Not the same everywhere: a cast edge is rounder than a milled one.
5. Seams: where two parts meet there is a gap, 0.0005 to 0.001 on devices, 0.004 on vehicles, with dark depth behind it.
6. Small things in groups with calm areas between: screws where something is really held, a cable that begins and ends somewhere,
   vents in front of what gets hot. repeat for screws and slots.
7. Marks: a type plate, arrows, warnings with add_label, small and straight.

Flat faces must look flat: if grey clouds lie on them, there are too few edges beside the bevel or the shading is smooth across a
sharp edge. Use the settings of BEVEL to keep the normals of flat faces (harden_normals), or run_command object.shade_auto_smooth with 30 degrees.

Check:
- look RENDERED with one long lamp from the side: every edge carries a thin line of light. An edge without one is still a razor.
- look close at each cut: no slivers, no holes in the skin. check_scene.
- Turn it: from no side may it be only a box.
