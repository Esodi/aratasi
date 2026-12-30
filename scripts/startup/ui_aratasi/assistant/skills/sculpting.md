title: Sculpting
for: organic forms such as faces, animals, bodies, rocks and cloth folds
stage: SCULPT
words: sculpt, clay, face, head, creature, animal, monster, statue, rock, stone, organic, nose, body, muscle, wrinkle, bust, dragon
tools: sculpt
---
From large to small. Do not add detail before the big form reads well from the side.

1. Block out with spheres: for a head, one for the skull (about 0.18 wide, 0.23 high, 0.22 deep), one smaller for the jaw,
   lower and to the front. Join them with object.join.
2. Make one skin of it: give the first sculpt call detail, about 1/60 of the height. Points are then that far apart everywhere.
3. Big forms with Grab and a large radius (a quarter of the head). Use symmetry X for faces and bodies.
4. Middle forms with Clay Strips or Draw at strength 0.3 to 0.5: brow, cheeks, nose, lips. Hollow with the direction
   turned round: eye sockets, below the cheekbones.
5. Smooth between passes, at strength 0.3 to 0.5, so that lumps go but forms stay.
6. Only then a smaller detail, about 1/150, and fine work: Crease Sharp for eyelids and folds. detail is about an eighth of the
   radius of the finest brush; coarser gives lumps. It works at any size: a hill of 500 m takes detail 5 and radius 40.

With a 3D model from the person to work after: read_reference tells its measures. Block out all its large parts (also ears, chin,
tail), join them, then follow_model with detail about 1/100 of the size: it takes the exact form. compare_model shows what is
still off. Then sculpt what should be different from the reference.

Places on a face, from the front (-Y looks at you): eyes halfway up the head, one eye's width apart; bottom of the nose
halfway from brow to chin; mouth a third of the way from nose to chin; ears between brow and nose.

Aim strokes at points of the surface from read_mesh, not at points in the air. Radius in metres: a nose on a life-size
head is about 0.02. Several light strokes are better than one strong one. look from FRONT and RIGHT after every pass.
