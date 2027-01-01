title: Rooms, houses and furniture
for: indoor scenes, furniture, buildings, streets and towns
words: room, indoor, inside, interior, kitchen, bedroom, living room, bathroom, office, classroom, studio flat, apartment, house, home, cottage, cabin, building, tower, skyscraper, city, town, street, village, furniture, chair, table, desk, sofa, couch, bed, shelf, bookshelf, cabinet, wardrobe, lamp, curtain, rug, carpet, window, door, stairs, fence, wall, shop, cafe, restaurant
tools: furnish
---
furnish makes the room and all that belongs to it, at real size. For a picture that has to look real take the furniture that is seen well from
the library: find_in_library MODEL knows thousands of real sofas, chairs, tables, beds, lamps, rugs, mirrors and pots with photographed cloth and
wood, at their true size, front towards -Y like furnish. Say style, material and colour: "navy velvet sofa". furnish for the rest and offline.

1. ROOM first: size [width, depth, height], 4 x 4 x 2.6 m is small, 6 x 5 large. Leave open as it is, or give open ["FRONT"] when a
   ceiling belongs in the picture. openings: at least one window; light comes through it. Its floor is at the z of the room.
2. Large things next, with room and wall: SOFA, BED, SHELF, CABINET, DESK. Leave along out and it finds a free place. A NOTE tells
   what is in the way and which places are free: call it again with one of those.
3. Things in the middle: TABLE at location, then CHAIR with around and count. RUG before what stands on it.
4. On the walls: PICTURE over a sofa (up 1.3), CURTAINS at the window, SCREEN over a cabinet.
5. Small things make it lived in: POT_PLANT, LAMP on a table (size [0.3, 0.3, 0.48], location z = height of the table), books are in the SHELF.
6. Two or three colours in all, repeated: the same wood for everything, one colour for cloth, one for the wall.
7. Light: DAY with sun_from towards a window gives a patch of sun on the floor; NIGHT needs PENDANT and LAMP.
8. Camera inside the open side at eye height 1.5, lens 24 to 28, straight or into a corner. Keep walls upright: look_at at the same height.

People: act SIT on "Chair 1" or the sofa. A chair tucked under a table must be pulled back first (0.5 m) for somebody to sit down.
Doors: the leaf is a thing of its own, turn its z by 90 to open it; animate does it slowly. Then people can walk through.
Houses and towns: HOUSE with floors or a tall size, roof FLAT for towers; walls BRICK, PLASTER, CONCRETE, WOOD; lit true at night.
Different sizes and seeds make neighbours differ. A road is 6 m wide, a pavement 2 m, houses 3 to 8 m apart. STREET_LAMP every 20 m.
Outdoors: put the houses first and then call landscape, which makes the ground flat under them; FENCE follows the ground.
