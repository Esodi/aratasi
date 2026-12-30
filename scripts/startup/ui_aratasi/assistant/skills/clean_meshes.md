title: Clean meshes, unwrapping and models for games
for: orderly faces, loops for joints, fewer faces, unwrapped texture maps, export
words: topology, retopology, retopo, quads, low poly, low-poly, game ready, game-ready, unwrap, uv, uvs, uv map, seams, texel, triangles, optimise, optimize, lod, export for, unity, unreal, clean mesh, polycount
tools: run_command uv., run_command remesh, bake_textures
---
First: does it bend, and how near is it seen? A rock may be any triangles. What bends needs rows of four-cornered faces.

Loops for what bends:
- Three rows across every elbow, knee and finger joint, five if it bends far. They run round the limb, not along.
- Rings round eyes and mouth, 4 to 6 of them; one line from the nose round the mouth to the chin. Rings stay closed: a line that winds
  like a screw makes ugly folds.
- Points where 3 or 5 lines meet lie in quiet places: cheekbone, forehead, shoulder blade. Never on a lid, a lip corner or a joint.
- An even remesh is good to sculpt, not to move. A face from add_person already has its rings: keep that mesh, put detail on it with
  MULTIRES or a relief picture.

Fewer faces: edit_part DELETE what nobody sees; DECIMATE for stones and scans; a new skin with run_command object.quadriflow_remesh and a face
count, then SHRINKWRAP to the old one. Small thing in a game 500 to 3000 triangles, main thing 5000 to 15000, person 15000 to 60000; phones a third
of it. Compare the outline with the old one: that is what is seen.

Unwrapping:
1. Size applied (object.transform_apply), copies removed (check_scene).
2. Seams where nobody looks: inside of legs and arms, back of the head, below, and along every sharp edge. Never across a face or front.
3. uv.unwrap with a margin; boxes and buildings uv.smart_project with an angle of 66 degrees. use_textures and use_from_library do not need any of
   this: they lay pictures on at real size by themselves.
4. Same sharpness everywhere: 512 dots per metre for what is seen from 3 m, 1024 for what is close; a 2048 picture then covers 4 or 2 m. The
   main thing may have double.
5. Distance between islands: size of the picture divided by 128.

Then bake_textures and export. A checkerboard on it (edit_nodes: Checker Texture through UV) has to show squares, all of one size.
