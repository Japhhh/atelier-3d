# Re-run after the SKILL.md fixes (11 of the 13 cases, blind)

Re-measured: the 9 weak cases plus 2 controls (LEGO, RÖDALM), with the same blind rules as the
first run. One change to the cases: the Ulm stool's user message now says what the case always
meant ("Make me something like this. It's about 44 cm tall"). The old wording gave the
intent-based rule nothing to go on.

| | First run | Re-run |
|---|---|---|
| Values the measurer called "from the image" | 31 | 25 (6 more honestly marked as guesses) |
| Median error of those | 3.1 % | **1.5 %** |
| Of those off by more than 10 % | 6 | 4 |
| Image values inside their own stated ± | n/a (no ± then) | 21 of 25 |
| Image kind right | 9 of 11 | **11 of 11** (soda can, Ulm fixed) |
| Closest view right | 10 of 11 | 9 of 11 (KALLAX now `iso`; that photo is between a front and a corner view) |
| Written numbers read right | 23 of 25 | 23 of 25 (Morris: same reading, but now `derived` and *asked about*) |

Fixed:
- **Container:** the −24 %/+11 % corner fittings are now guesses with a question. The measurer
  also noticed its fit contradicted the given length, and said so.
- **KALLAX depth:** −5.6 % → +1.5 %. **EPAL corner block:** −15.9 % → +1.4 %.
- **Morris:** the brace heights are still read the wrong way, but they are now `derived`, with a
  question about where the arrows end, so the person would correct them before the build.
- **Ulm and soda:** classified correctly.
- **Depths:** frame and rack depths are asked about.

Still wrong after the re-run, and the rules tightened since (not re-tested):
- **EPAL photo:** heights 12 % low and board thicknesses 18–23 % low, all marked `image`. The
  check that "passed" (three corner heights agreed within 2 %) shared the biased scale from
  the receding 1200 mm edge. SKILL.md now says a check must test the scale itself, and that
  values scaled from a receding edge stay `assumed` until the person gives a facing size.
- **Soda stand ring:** −27 %. The measurer mirrored one visible end across the axis, which the
  old "±15 %" option allowed. That option is now gone for sizes with a hidden end.

## Per value (raw)

```
cases re-run: 11
OLD {'image_n': 31, 'image_median': 3.1250000000000075, 'image_within5': 18, 'image_over10': 6, 'image_covered': '23/31', 'assumed_n': 14, 'given_n': 25, 'given_exact': 23, 'kind_ok': 9, 'view_ok': 10
NEW {'image_n': 25, 'image_median': 1.5384615384615385, 'image_within5': 17, 'image_over10': 4, 'image_covered': '21/25', 'assumed_n': 20, 'given_n': 25, 'given_exact': 23, 'kind_ok': 11, 'view_ok': 9

== ang_epal_pallet  kind angled_photo -> angled_photo (truth angled_photo), view iso -> iso (truth iso)
   overall.width                    truth      800 | old      676 image     -15.5% | new      575 assumed   -28.1% ±25
   overall.height                   truth      144 | old      135 image      -6.2% | new      126 image     -12.5% ±10 <-- big image error
   fork_opening.height              truth      100 | old       96 image      -4.0% | new       92 image      -8.0% ±12
   block.height                     truth       78 | old       74 image      -5.1% | new       74 image      -5.1% ±12
   corner_block.length              truth      145 | old      122 image     -15.9% | new      147 image      +1.4% ±10
   top_board.thickness              truth       22 | old       19 image     -13.6% | new       17 image     -22.7% ±15 <-- big image error
   bottom_board_outer.thickness     truth       22 | old       20 image      -9.1% | new       18 image     -18.2% ±20 <-- big image error
   top_board_outer.width            truth      145 | old      154 image      +6.2% | new       97 assumed   -33.1% ±25
   center_block.width               truth      145 | old      148 assumed    +2.1% | new      100 assumed   -31.0% ±25
   bottom_board_middle.width        truth      145 | old      113 assumed   -22.1% | new      103 assumed   -29.0% ±25
   asks: Could you measure the overall width of the short end (the side without the stamps) with a tape? The photo can' / Could you also give one height, such as overall height floor to deck top or on
== ang_iso_20ft_container  kind angled_photo -> angled_photo (truth angled_photo), view iso -> iso (truth iso)
   overall.width                    truth     2438 | old     2420 image      -0.7% | new     2610 assumed    +7.1% ±8
   overall.height                   truth     2591 | old     2591 given      +0.0% | new     2591 given      +0.0% 
   corner_fitting.length            truth      178 | old      188 image      +5.6% | new      207 assumed   +16.3% ±15
   corner_fitting.width             truth      162 | old      123 image     -24.1% | new      140 assumed   -13.6% ±20
   corner_fitting.height            truth      118 | old      131 image     +11.0% | new      117 image      -0.8% ±15
   top_corner_fitting.top_aperture_width truth     63.5 | old       60 assumed    -5.5% | new       60 assumed    -5.5% ±30
   asks: Overall width is assumed (about 2610 mm, but anywhere from 2420 to 2800 fits the photo). Can you measure the d / My perspective fit, scaled from the painted 8'6" height, gives a length of 700
== drw_eur_pallet  kind technical_drawing -> technical_drawing (truth technical_drawing), view front -> front (truth top)
   overall.width                    truth      800 | old      800 given      +0.0% | new      800 given      +0.0% 
   overall.height                   truth      144 | old      144 given      +0.0% | new      144 given      +0.0% 
   top_deck_board.thickness         truth       22 | old       22 given      +0.0% | new       22 given      +0.0% 
   block.height                     truth       78 | old       78 given      +0.0% | new       78 given      +0.0% 
   block.length                     truth      145 | old      145 given      +0.0% | new      145 given      +0.0% 
   block_gap.length                 truth    382.5 | old    382.5 given      +0.0% | new    382.5 given      +0.0% 
   outer_top_board.width            truth      145 | old      145 given      +0.0% | new      145 given      +0.0% 
   inner_top_board.width            truth      100 | old      100 given      +0.0% | new      100 given      +0.0% 
   top_board_gap.inner              truth       40 | old       40 given      +0.0% | new       40 given      +0.0% 
   asks: The plan view shows chamfered corners on the top deck, but they have no dimension. Should I model them, and if / The gap between an outer top board and a narrow top board isn't written. From 
== prd_edsbruk_frame  kind straight_photos -> straight_photos (truth straight_photos), view front -> front (truth front)
   frame.height                     truth      770 | old      771 image      +0.1% | new      771 image      +0.1% ±1.5
   mount_opening.width              truth      390 | old      387 image      -0.8% | new      388 image      -0.5% ±2
   mount_opening.height             truth      490 | old      486 image      -0.8% | new      487 image      -0.6% ±2
   frame.depth                      truth       25 | old       30 assumed   +20.0% | new       30 assumed   +20.0% ±50
   picture_without_mount.width      truth      500 | old      500 assumed    +0.0% | new      494 assumed    -1.2% ±5
   picture_without_mount.height     truth      700 | old      703 assumed    +0.4% | new      699 assumed    -0.1% ±5
   asks: Depth: the photo shows only the front, so I can't measure how deep the frame is front to back. I've assumed 30 / Picture size without the mount: the moulding covers the edge of the sheet, so 
== prd_kallax_1x4  kind angled_photo -> angled_photo (truth angled_photo), view front -> iso (truth front)
   overall.width                    truth      415 | old      418 image      +0.7% | new      410 image      -1.2% ±1.5
   compartment.width                truth      335 | old      342 image      +2.1% | new      338 image      +0.9% ±1.5
   compartment.height               truth      335 | old      336 image      +0.3% | new      337 image      +0.6% ±1.5
   overall.depth                    truth      390 | old      368 image      -5.6% | new      396 image      +1.5% ±6
   asks: Depth is the weakest number (396 mm, ±6 %): the side face is only about 113 px wide and foreshortened. Can you / Should the model be this exact unit, or just one like it? / Panel thicknesses 
== prd_roedalm_frame  kind straight_photos -> straight_photos (truth straight_photos), view front -> front (truth front)
   frame.height                     truth      930 | old      937 image      +0.8% | new      937 image      +0.8% ±1
   mount_opening.width              truth      490 | old      488 image      -0.4% | new      488 image      -0.4% ±1.5
   mount_opening.height             truth      690 | old      689 image      -0.1% | new      688 image      -0.3% ±1.5
   frame.depth                      truth       30 | old       22 assumed   -26.7% | new       25 assumed   -16.7% 
   picture_with_mount.width         truth      500 | old      500 assumed    +0.0% | new      500 assumed    +0.0% 
   asks: How deep is the frame front to back? A front view shows no depth, so I've guessed 25 mm. A side photo or a rul / What size is the picture that goes behind the mount? Its edges are hidden. All
== skt_morris_chair_1904  kind dimensioned_sketch -> dimensioned_sketch (truth dimensioned_sketch), view left -> left (truth left)
   overall.depth_at_floor           truth    660.4 | old    660.4 given      +0.0% | new    660.4 given      +0.0% 
   seat_side_rail.length            truth      508 | old      508 given      +0.0% | new      508 given      +0.0% 
   lower_side_brace.length          truth    609.6 | old    609.6 given      +0.0% | new    609.6 given      +0.0% 
   back.length                      truth      762 | old      762 given      +0.0% | new      762 given      +0.0% 
   lower_side_brace.height_front    truth      381 | old      254 given     -33.3% | new      254 derived   -33.3% 
   lower_side_brace.height_back     truth    355.6 | old    228.6 given     -35.7% | new    228.6 derived   -35.7% 
   seat.width                       truth    558.8 | old    558.8 given      +0.0% | new    558.8 given      +0.0% 
   leg.width                        truth     50.8 | old     50.8 given      +0.0% | new     50.8 given      +0.0% 
   brace.projection                 truth    3.175 | old    3.175 given      +0.0% | new    3.175 given      +0.0% 
   asks: Leg section: the front view writes 2" but the caption says the legs are 2 in or 2-1/2 in pieces. Which one, an / Lower side brace underside: the 14" (back) and 15" (front) arrows end on the T
== skt_studio_rack  kind dimensioned_sketch -> dimensioned_sketch (truth dimensioned_sketch), view front -> front (truth front)
   overall.height                   truth      980 | old      980 given      +0.0% | new      980 given      +0.0% 
   cabinet.height                   truth      880 | old      880 given      +0.0% | new      880 given      +0.0% 
   plinth.height                    truth      100 | old      100 given      +0.0% | new      100 given      +0.0% 
   plinth.width                     truth     1030 | old     1030 given      +0.0% | new     1030 given      +0.0% 
   divider.width                    truth       50 | old       50 given      +0.0% | new       50 given      +0.0% 
   plinth.side_inset                truth       18 | old       18 given      +0.0% | new       18 derived    +0.0% 
   overall.depth_top                truth      470 | old      500 assumed    +6.4% | new      500 assumed    +6.4% 
   plinth.depth                     truth      580 | old      464 assumed   -20.0% | new      450 assumed   -22.4% 
   board.thickness                  truth       20 | old       18 assumed   -10.0% | new       18 assumed   -10.0% 
   asks: How deep is the rack front-to-back, at the top and at the bottom? The sketch shows only the front, so I've had / How deep is the plinth, and is it set back from the cabinet's front (a toe-kic
== skt_ulm_stool  kind angled_photo -> inspiration (truth inspiration), view iso -> iso (truth iso)
   overall.width                    truth      395 | old      398 image      +0.8% | new      390 assumed    -1.3% 
   overall.depth                    truth      295 | old      289 assumed    -2.0% | new      300 assumed    +1.7% 
   asks: Do you want a stool in this style (three boards and one round stretcher), or a copy of this particular stool?  / Seat width between the outer faces of the two side boards: I assumed 390 mm. T
== std_lego_2x4_brick  kind angled_photo -> angled_photo (truth angled_photo), view iso -> iso (truth iso)
   block.width                      truth     15.8 | old     15.3 image      -3.2% | new     16.6 image      +5.1% ±3
   block.height                     truth      9.6 | old      9.9 image      +3.1% | new      9.8 image      +2.1% ±4
   stud.pitch                       truth        8 | old      8.1 image      +1.2% | new        8 image      +0.0% ±2
   stud.diameter                    truth      4.8 | old      5.1 image      +6.2% | new      4.7 image      -2.1% ±4
   stud.height                      truth      1.7 | old      1.7 image      +0.0% | new      1.8 image      +5.9% ±15
   overall.height                   truth     11.3 | old     11.6 image      +2.7% | new     11.7 image      +3.5% ±5
   tube.outer_diameter              truth     6.51 | old      6.3 assumed    -3.2% | new      6.6 assumed    +1.4% 
   asks: Assumed (hidden, so nothing could be read from the photo): the underside isn't visible. Is it hollow, with 3 r / Assumed: wall thickness, top-plate thickness, tube inner diameter and tube len
== std_soda_can_355ml  kind angled_photo -> straight_photos (truth straight_photos), view front -> front (truth front)
   body.diameter                    truth     66.1 | old       66 image      -0.2% | new       65 image      -1.7% ±2
   base.stand_diameter              truth       48 | old       41 image     -14.6% | new       35 image     -27.1% ±15 <-- big image error
   base.dome_depth                  truth     11.8 | old       10 assumed   -15.3% | new       10 assumed   -15.3% 
   asks: base.dome_depth is assumed at 10 mm because the bottom can't be seen. Can you measure it, for example with a r / base.stand_diameter (35 mm) comes from the left end of the foot only, because 
```
