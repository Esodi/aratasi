title: Textures, age and labels
for: rust, dirt, moss, snow and wear on things, labels and writing, texture pictures from files, baking for games
stage: PAINT
words: texture, textures, rust, rusty, worn, worn out, old, dirty, dirt, dusty, dust, moss, mossy, scratched, scratch, scratches, cracked, cracks, stain, stains, stained, soot, wet, snowy, covered in snow, weathered, aged, abandoned, neglected, ruined, label, sticker, logo, sign, decal, lettering, bake, baking, normal map, game
tools: weather, add_label, bake_textures
---
The person's own pictures: use_textures with all pictures of the set, or their folder, and size, the width in reality of what the
picture shows (a piece of brick wall 1 to 2 m, wood 0.5 to 1 m, cloth 0.2 to 0.5 m). Never build this from nodes by hand.

Age and weather: weather, one call for each kind. It finds the edges, corners and top sides by itself. Put the clean material on first.
- Painted metal: WORN 8 to 15, RUST 10 to 40, DIRT 30. Old machine: also STAINS 25. An abandoned one: RUST 60, MOSS 15.
- Wooden furniture: WORN 8 with under WOOD, SCRATCHES 30, DUST 40. Stone and plaster: DIRT 40, CRACKS 30, MOSS 20, STAINS 30.
- After rain: WET 50 to 70. Winter: SNOW 80. After a fire: SOOT 50. New things: nothing, or DUST 15.
- Things of one place share kinds and amounts, each with another seed. Two or three kinds are enough; the material must still be seen.
- size is the width of the patches: about a third of the thing by itself. Give it to things of very different size that stand together.
- Rust that spreads, snow that settles in a film: grows_from 0 and seconds.

Labels, signs, logos, writing: add_label with a width that is less than the side it is on; the answer says how much of it lies on the
surface. Put it on before the dirt or after, it is always under it. For a round thing keep the width under a third of the way around.

For a game or another program: finish everything, then bake_textures, then export. 1024 pixels for something small, 2048 usually, 4096
for the main thing. A sculpture with very many faces: make a simple copy in the same place (add_modifier DECIMATE), then bake_textures
with names the copy and detail_from the sculpture.
