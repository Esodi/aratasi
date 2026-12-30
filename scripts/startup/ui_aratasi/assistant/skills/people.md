title: People
for: men, women, faces, skin, hair and everything that makes a person believable
words: face, portrait, likeness, photo, selfie, look like, man, men, woman, women, person, people, human, boy, girl, skin, hair, beard, eyebrow, eyelash, pimple, freckle, wrinkle, warrior, soldier, king, queen, old man, character
tools: add_person, add_skin
---
Work like a team, one trade after the other. Finish each before the next, and look closely after each.

1. Plan (planner). Who is it: age, build, height, hair, mark of life? Write it down with plan: size [0, 0, height], since only the
   height is chosen, and under details every small thing you will make: hairline, stubble, moles, a pimple, folds beside the mouth, nails, seams of the clothes.
2. Figure (anatomist). add_person with kind, build, height, age and origin; another number for face is another person. Never build one
   from balls and boxes. Keep the landmarks it answers with. Try two or three faces.
   With a 3D model of a body: follow_model right after add_person, before all else.
3. Likeness (sculptor). shape_face changes the face, before hair and movement. With a photo: look, view REFERENCE, region close
   round the face, closer for eyes, nose and mouth; read places off the rulers; FROM_PHOTO; correct what it calls off;
   then a photo from the side. Without one: CHANGE with 1 to 4 parts, 2 to 4 mm each (JAW_WIDTH, NOSE_LENGTH, EYES_APART). It is alike,
   not a portrait: say so. Somebody real is always an adult, dressed, and never shown at what they did not do as if it were true. Then
   sculpt at the landmarks what only this person has: a scar, a broken nose. Radius for a nose 0.015, a lid 0.004, a fold 0.003.
4. Skin (skin artist). add_skin draws folds and lines as at the age; wrinkles changes how many. Give the skin's colour (light #E0B090, medium #B87A55, brown #8A5A3C, dark #4A2E20). Redness 0.3 to 0.5;
   oiliness 0.3, more on a forehead. Then single marks at points of the skin, all different in size: one or two pimples (0.002 to 0.004)
   on cheek, chin or forehead, a mole or two, freckles with count and spread if they suit. Not in rows, not mirrored.
5. Hair (groomer). add_hair one kind after the other: SCALP, EYEBROWS, LASHES, then STUBBLE or BEARD, then BODY for bare arms and legs.
   Length: cropped 0.01, short 0.04, chin 0.18, shoulder 0.3. Real strands are 0.00006 to 0.0001 thick. Curl 0 straight, 0.5 wavy, 1 tight.
   Brows, lashes and beard are a little darker than the hair. Frizz 0.1 to 0.2, so that some strands go their own way.
6. Clothes (tailor). Dress every figure unless the person asks for an artist's mannequin. Duplicate the skin where cloth lies, move it out
   by 0.003 to 0.01, give it thickness with SOLIDIFY 0.0015, folds at elbow, armpit, knee and waist, then hems and seams.
7. Light and picture (photographer). A large soft light from one side and above, a weak one opposite, one behind for the edge of the hair.
   Lens 85 for a portrait at the height of the eyes.

8. Movement (animator). act lets the figure walk, run, sit, wave, point, reach and more, one call after the other. Do it last: skin, hair
   and clothes that are there by then go along; clothes added later are named in together.

After each step look closely: around a landmark with width 0.08 for skin and 0.3 for the whole face, style RENDERED.
