# Style: Textbook (after Budak)

Mode: extends Circuits with one presentation, `textbook` (library BUDAK_2pt,
twin: false). The look is emulated from photographs of A. Budak, *Circuit
Theory Fundamentals and Applications* (Prentice-Hall): Figs. 1-1,
1-22, 4-32, 4-33 and others. The photos are not in the repository; every
number below was measured off them and checked by overlaying a render on
the photo at the same scale (see the tutorial,
docs/guides/emulate-a-book-with-claude.md).

Scale: the book's wire is 2 units (1.37 px in the Fig. 4-33 photo, so 1.46
units per px there). Everything else is a multiple read off the photo.

Wire and leads: 2. Corners on wires square (presentation wire styles set
  corner_radius 0); leads butt.
Body outline: 1.75 (circles, arcs, coils, zigzag); rays 1.3. Round joins on
  bodies; round caps only on bars (capacitor plates, transistor bars).
Fill: none, black; the terminal is an open circle filled white.
Resistor: zigzag of 8 points, 9.5 wide, 40 long.
Inductor: looped coil, 4 arches and 3 loops, 47 long; arches 6.5 off the
  wire, loops 4 below it; ends on an arch, leaving the lead in line with it.
Capacitor: one flat and one curved plate, 18 wide, centres 4 apart, the
  curved plate's ends 1.8 beyond its middle.
Sources: plain circle, radius 18. The + (arm 9.5, stroke 1.75) stands up and
  to the left of the upper lead, 9 and 9 off where the lead meets the
  circle, clear of both. The current source's arrow runs from 10.5 below the
  centre to its tip 8.5 above.
Meters: circle radius 15.5, upright serif V or A at 17, + as on a source.
Lamp: bulb = a source circle; legs 25 apart run straight up through it into
  a filament with two humps and one hanging loop; 6 rays at 17.5, 44.5 and
  72 degrees either side of straight up, from R + 6.5 to R + 21.5.
Arrowheads: filled, 13 long by 8.5 wide, back swept in by 0.15 of the length;
  the shaft reaches into the notch so no white shows. Mesh arrows: an open
  arc of radius 34 from 111 degrees round to three o'clock, the head carrying
  straight on down from there.
Lettering: labels Times New Roman italic at 21; math in Computer Modern
  (its italic v is round, as in the book; STIX's reads as nu).
Transistors (new, not in the book): circle envelope radius 16, filled base
  bar, the same arrowheads scaled to 7.5 by 5.
Size: 20 grid; two-terminal parts 80 port to port.
Decided: 2026-12-18 by Joe, over four rounds of review (the tutorial is the
  transcript).
