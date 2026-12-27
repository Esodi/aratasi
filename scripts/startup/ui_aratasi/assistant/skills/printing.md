title: 3D printing
for: making a shape that a 3D printer can make
stage:
words: 3d print, 3d-print, print it, printer, printable, stl, watertight
---
- Sizes are real: ask for the wished size if it is not said, and set it with update_object size, in metres (50 mm is 0.05).
- One closed skin: join the parts with BOOLEAN UNION or a voxel remesh, not only by pushing them into each other.
- Walls at least 1.2 mm, thin pins at least 2 mm, raised letters at least 0.8 mm wide and high.
- A flat bottom, at z 0. Overhangs up to 45 degrees print without supports: use chamfers instead of level undersides.
- Moving or fitting parts need 0.3 mm of space on every side.
- Apply modifiers and scale before the check: object.convert to MESH, object.transform_apply with scale.
- check_scene with the name must report no holes, no doubled points and no overlaps. Say what is left if it does.
