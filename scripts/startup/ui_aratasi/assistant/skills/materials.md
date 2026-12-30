title: Materials
for: colour and surface, such as wood, metal, glass, stone and cloth
stage: PAINT
words: material, paint, looks like, look like, colour, color, texture, wood, metal, glass, gold, copper, silver, plastic, leather, fabric, shiny, matte, marble, brick, transparent, stripe, glow, glowing
tools: set_material
---
Start with set_material and one of its ready-made materials. Refine it with edit_nodes on the Principled BSDF.

The grain of a ready-made material grows with the thing it is on. pattern_size sets its real width in metres: wood 0.02 to 0.1,
brushed metal 0.002, stone 0.05, concrete 0.5. Use it on anything large, and on parts of different sizes that belong together.

Values that look real:
- Wood: roughness 0.45 to 0.65, a little colour change along the grain (noise stretched 1 : 8, or a wave texture).
- Bare metal: metallic 1. Polished 0.1 to 0.2 rough, brushed 0.3 to 0.4, worn 0.5. Gold #F2C46B, copper #E8976B, steel #C8CACC.
- Painted metal and plastic: metallic 0, roughness 0.3 to 0.5.
- Glass: transmission 1, roughness 0 to 0.05, IOR 1.45. It needs something behind it and light to show.
- Water: IOR 1.33. Stone and concrete: roughness 0.8 to 0.95 with a fine bump. Cloth: roughness 0.9 and some sheen.
- Skin, wax, marble: subsurface 0.05 to 0.2.
- Glow: emission strength 2 to 10.

Rust, dirt, moss, snow, labels and the person's own texture pictures: read_skill textures. They lie on top of the material made here.

Colour in an exact place (a stripe, lips, a spot): paint, over the material that is there. Patterns all over: edit_nodes.

Colours: nothing real is pure black, white or full red. Stay between #101010 and #F0F0F0 and take the strength out of
strong colours by a fifth. Two or three colours for one object are enough.

Surfaces are never even: noise with scale 5 to 20 into roughness, plus or minus 0.1. Bump strength 0.05 to 0.3 with
distance in metres (0.001 for wood grain), or it looks like a mountain range.

Read a material before you change it, change only what was asked, then look with a rendered view.
