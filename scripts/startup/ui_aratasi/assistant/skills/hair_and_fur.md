title: Hair and fur
for: hairstyles, beards, brows, fur of animals, strand by strand
words: hair, hairstyle, haircut, curly, ponytail, braid, bald, beard, moustache, mustache, stubble, fur, furry, fluffy, mane, eyebrows, eyelashes, afro, dreadlocks, wig
tools: add_hair
---
Hair is read as a form first, as locks second, as strands last.

Real numbers: 80000 to 140000 strands on a head, each 0.00007 thick, 0.00005 on a child, 0.0001 for a beard. Brows about 250 each, 0.008 long; upper lashes 100, 0.009 long
and curled up, lower 60, 0.006. Grey hair is thicker and more wiry.

1. The shape of the whole from the side and the back: where does it stand away from the head? It lies 0.01 to 0.03 above the skull, never on it.
2. On a person take a haircut: SCALP with style, the nearest of BUZZ, CROP, SIDE_PART, SWEPT_BACK, BALDING, PIXIE, SHORT_WAVES, BOB, SHOULDER, LONG, PONYTAIL,
   BUN, BRAID, CURLS, AFRO. It knows hairline, whorl, parting, layers and how hair lies round ears and shoulders. Change it with length, parting, fringe, curl
   and color; leave out count, clump and direction. Do not write a script for hair.
3. Without style, for a cut that is not there: length, direction, parting; clump 0.3 for clean hair, 0.6 for wet, 0.5 with curl for waves.
4. frizz 0.1 to 0.2: without a few strands off the outline it is a helmet.
5. Hairline: thin and short at the edge, uneven, small hairs at the temples and the neck. Never a line drawn with a ruler.
6. Brows: from the nose upwards, then outwards; thinner at the tail; two that are not mirrored. Lashes in small groups.
7. Beard: STUBBLE 0.002 to 0.004 over the whole region first, then BEARD; thinner on the cheeks, darkest at chin and lip, coarser than hair on the head.
8. Colour never one: root darker, ends lighter, some strands of another shade. Natural black is #17110D, brown #3B2417, blond #B58B55, red #7A3519, grey #8E8A85.
   Never full black.
9. Fur: from nose to tail and down the legs, short at face and legs. On a body from form_body FUR knows all that: give only count, 250000 or more. Elsewhere
   lie_down 0.6 to 0.8 and direction.

Old people: SHORT_WAVES, BOB or BUN, thinner; men often BALDING or CROP. Long hair moves with small_motion.

Light: a lamp from behind makes the edge glow, and only then hair looks like hair. look RENDERED with width 0.3. Faults: scalp shines through at the
parting, all tips at one length, thick as wire, one colour.
