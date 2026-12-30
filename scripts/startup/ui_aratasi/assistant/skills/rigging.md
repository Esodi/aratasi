title: Skeletons and controls
for: giving a model bones, joints and controls so that it can be posed and moved
stage: ANIMATE
words: rig, rigging, rigged, skeleton, armature, bones, bone, joints, skinning, weight paint, weights, inverse kinematics, ik, puppet, poseable, make it poseable, game character
tools: run_command armature, run_command pose.
---
People from add_person get a skeleton by themselves from act. This is for animals, robots, creatures and machines.

1. The model is finished, in real size, faces -Y, stands on z 0, legs a little apart and slightly bent. Its scale is applied (object.transform_apply).
2. Stiff things need no bones: robots, lamps, cars. Give every part its middle at its joint, then tie one to the next: animate with together, or parent them.
   One part, one joint, turned about one axis.
3. Soft things: an armature with one bone from joint to joint, in the middle of the limb, not at its surface. Hips are the first bone; spine 3 to 4, neck 1 to 2,
   head, each leg 3 to 4, tail 5 to 8, jaw 1. Elbows and knees bend 5 to 10 degrees in rest, so that they know the way.
4. Names with .L and .R at the end; then armature.symmetrize makes the other side. Rolls alike, so that one axis always bends.
5. Tie the skin to it: object.parent_set with type ARMATURE_AUTO. Hard parts (teeth, eyes, armour) go wholly with one bone.
6. Feet and hands that have to stay somewhere get an aim: an IK constraint of 2 bones, with a target of its own on the ground and one for the knee.

Try it before anybody animates, one joint after the other: elbow and knee 120 degrees, shoulder 90 up, hip 90 forward, wrist turned 80, head 60.
- A joint that grows thin, or a wrist that looks like a wrapped sweet: spread the turn over two bones, or give the points between more even weights.
- Something far away moves too: its points belong to the wrong bone. For every point the shares add up to 1, at most 4 bones for games.
- The knee flips: it was straight in rest, or its aim is behind it.

Points that belong to no bone stay behind: move the whole and look. Take test poses back at the end. Tell the person the names of the controls.
