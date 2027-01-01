title: Making surfaces real
for: what tells real materials from plastic: shine that varies, scale, layers, photographed pictures
words: photorealistic, photo-realistic, realistic, lifelike, surface, surfaces, pbr, roughness, shader, looks fake, looks plastic, look development, ultra realistic, ultrarealistic
tools: edit_nodes, use_from_library, use_textures
---
Order: photographed surface first (find_in_library, use_from_library), the person's own pictures second, calculated ones third. Then variation, then traces.

1. Neutral light while you judge: a grey sky or studio, no colour. A surface that only looks right in orange light is wrong.
2. Real width. Wood grain lines 0.002 to 0.01, weave 0.001, leather pores 0.001 to 0.002, bricks 0.24, concrete spots 0.02. The most frequent
   fault is a pattern three times too large.
3. Metal or not: metallic is 1 or 0, never between, except dust on metal. Rust, dirt, paint are 0.
   Colours of bare metal, linear: gold 1.0 0.77 0.32, copper 0.94 0.63 0.53, silver 0.96 0.95 0.92, iron 0.53 0.51 0.49, aluminium 0.91 0.92 0.92.
   Others: coal 0.04, dark earth 0.1, dry earth 0.25, skin 0.3 to 0.6, white paint 0.8, snow 0.85. Nothing brighter.
4. Shine is what the eye believes. Roughness: mirror 0.02, polished metal 0.1, glazed ceramic 0.1, car paint 0.03 on top, plastic 0.35, brushed
   metal 0.4, leather 0.5, skin 0.45, oiled wood 0.45, raw wood 0.7, rubber 0.8, concrete 0.9, cloth 0.9. And never even: large clouds of plus or minus
   0.1, small ones of 0.05, and smoother where hands touch.
5. Relief: distance in metres and small. Orange skin on paint 0.00005, plaster 0.0005, brick joints 0.005. In light from the side it must not look like
   mountains.
6. Light that goes in: skin, wax, milk, marble, leaves, fruit, cheese. Subsurface Weight 0.1 to 1, radius in metres: skin 0.001 to 0.004, marble 0.003, wax
   0.005. Thin leaves and curtains let light through (Transmission or Translucent).
7. A second layer: lacquer, water, oil, dust. Coat for lacquer, sheen for velvet and dust.
8. Neighbours differ: two boards, two tiles, two chairs never have exactly the same tone. Change colour by 3 to 8 percent for each.

look close with style FINAL, light from the side, then from far. Is it still clear what it is made of if you take the colour away? If not, the shine is wrong.
