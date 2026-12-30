title: Cars and other vehicles
for: cars, trucks, motorcycles, trains, planes, ships: stance, body, gaps, wheels, lamps
words: car, truck, van, bus, motorbike, motorcycle, vehicle, sports car, limousine, suv, jeep, racing car, plane, aeroplane, airplane, helicopter, wheel, tyre, tire
---
What makes a car a car is where the wheels stand. Get that right before anything else.

Measures of a usual one: length 4.3, width 1.8, height 1.45, axles 2.65 apart (length divided by 1.62), wheels 0.65 across, tyres 0.21
wide, track 1.55, floor 0.14 above the road, bonnet 0.95 high, bottom of the side windows 0.95 to 1.0. Between the tyres lie about 3 to
3.25 wheel diameters. Sports car: 4.5 x 1.9 x 1.25, wheels 0.70. Small car: 3.7 x 1.65 x 1.5. Truck cab: 2.5 wide, 3 high.
A named model has its own measures: use them if you are sure, or ask read_reference.

Rough whole, in at most 15 steps, everything there with its colour:
1. Four tyres: add_object TORUS or a create_surface profile, turned to lie across, foot at 0. repeat or MIRROR them.
2. Body in one: create_mesh, half of it with MIRROR, rows of points across the car at nose, front axle, windscreen foot, middle, rear
   window foot, tail. 6 to 8 points per row. SUBSURF 2. Seen from above it is a little barrel-shaped, never a box; the sides lean in
   above the shoulder; nose and tail are drawn round.
3. Cabin: dark glass as one form, narrower than the body, windscreen leaning 60 degrees from upright, rear softer; roof on top.
4. Wheel arches cut with a cylinder 0.06 larger than the tyre. The tyre fills them, level with the side.

Then the skin: move single points with edit_part and soft until the light runs clean. Doors, bonnet and boot lid: thin dark grooves
0.004 wide, 0.01 deep, all alike. Lamps are pockets with a reflector, a lens inside and glass in front. Grille with depth. Mirrors,
handles, wipers, plates 0.52 x 0.11, exhaust. Inside: seats, wheel, dashboard as simple dark forms, or the glass shows nothing.
Rim: one spoke, repeated in a circle, five nuts, a brake disc behind it. Tyre: a wall with a bead, grooves in the tread.

Paint: metallic 0 with a clear layer (edit_nodes: Coat Weight 1, Coat Roughness 0.03), roughness 0.4 below it; or metallic paint 0.6.
Check from the RIGHT, straight on: axles, roof line, how much floor is under it. Then RENDERED with long lamps above: the stripe of
light has to run from nose to tail without a wave. Planes and ships the same way: first the side view, then rows across, then details.
