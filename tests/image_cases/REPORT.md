# Blind test of Atelier image intake (SKILL.md step 1, "From an image")

## Headline

- **Cases:** 13 cases from 12 objects (the EPAL pallet appears twice, as a photo and as a drawing). By the gatherer's kind: 4 angled_photo, 3 straight_photos, 3 technical_drawing, 2 dimensioned_sketch, 1 inspiration. The mug case was left out, as asked.
- **Visible values measured from the image (29 values):** median |error| is **2.7 %**. **18 of 29 (62 %) are within the skill's claimed ±5 %.**
  - Square-on photos did very well: 7 of 7 within 1 %, median 0.4 %.
  - Angled photos were weak: 10 of 21 within 5 %, median 5.1 %, worst −24 %.
- **Written labels (41 values: drawings, sketches, the height mark painted on the container, caption text):** 39 of 41 read and used correctly. All 27 values from technical drawings came out exact. Both misses are on the 1904 Morris chair sketch. The digits were read correctly, but the measurer chose the other reading of where the dimension arrows end (−33 % and −36 %).
- **image_kind:** 11 of 13 correct. The soda can was called angled_photo (gatherer: straight_photos), which is defensible. The Ulm stool was called angled_photo (gatherer: inspiration). The skill classifies by what the image is, not by what the user asked for, so this miss was predictable.
- **Closest view:** 12 of 13 correct. For the EUR pallet drawing, which has three views, the measurer picked front where the gatherer expected top.
- **Hidden values labelled `assumed`:** 14 of 16. The two exceptions:
  - The soda can's stand ring, read from a shadowed silhouette and marked `image`: −14.6 %.
  - The KALLAX depth, read from a strongly foreshortened side and marked `image`: −5.6 %.

  The Morris 1/8 in brace projection was correctly taken as `given` from the caption. Assumed values had a median error of 5.5 % and a worst of 27 %. They were all flagged as guesses, which is the behaviour the skill asks for.
- **Parts recall:** median 0.95, mean 0.90. Two cases were weak:
  - Studio rack (0.5): it missed the rack rails the object is built around.
  - Ulm stool (0.56): it missed the foot strips and the seat underside.

## Results by image_kind (gatherer's kind)

| kind | cases | visible values from image or labels | median \|err\| | within ±5 % | notes |
|---|---|---|---|---|---|
| straight_photos | soda, EDSBRUK, RÖDALM | 7 image | 0.4 % | 7/7 (all ≤0.8 %) | Clean edges on single front views. The flat ±5 % rule is too pessimistic here. |
| angled_photo | LEGO, EPAL photo, container, KALLAX | 21 image | 5.1 % | 10/21 | KALLAX 3/3 and LEGO 5/6 good. EPAL 1/8 and container 1/4 poor. |
| technical_drawing | Pi 4, EUR drawing, 19-inch rack | 26 given | 0 % | 26/26 | Pixel cross-checks were done but correctly overridden by the labels. |
| dimensioned_sketch | studio rack, Morris chair | 14 given or derived | 0 % (except 2) | 12/14 | Both misses come from the ambiguous arrow endpoints on the Morris sketch. |
| inspiration | Ulm stool | 1 (marked image) | 0.8 % | 1/1 | Should have been all `assumed` under the skill's rules. It wasn't classed as inspiration. |

## Per-case table

| case | kind (truth / got) | view (truth / got) | image values: median \|err\| (worst) | labels correct | hidden values labelled assumed | parts recall |
|---|---|---|---|---|---|---|
| std_lego_2x4_brick | angled / angled | iso / iso | 2.9 % (stud.diameter +6.2) | – | 1/1 | 0.95 |
| std_soda_can_355ml | straight / angled | front / front | 0.2 % (1 value) | – | 1/2 (stand ring marked image, −14.6) | 0.95 |
| ang_epal_pallet | angled / angled | iso / iso | 7.7 % (corner_block.length −15.9) | – | 2/2 | 0.91 |
| ang_iso_20ft_container | angled / angled | iso / iso | 8.3 % (corner_fitting.width −24.1) | 1/1 (painted 8'6") | 1/1 | 1.0 |
| drw_raspberry_pi_4 | drawing / drawing | top / top | – | 9/9 | – | 1.0 |
| drw_eur_pallet | drawing / drawing | top / **front** | – | 9/9 | – | 1.0 |
| drw_rack_19_inch | drawing / drawing | front / front | – | 8/8 | 1/1 | 1.0 |
| prd_edsbruk_frame | straight / straight | front / front | 0.8 % | – | 3/3 | 1.0 |
| prd_roedalm_frame | straight / straight | front / front | 0.4 % | – | 2/2 | 1.0 |
| prd_kallax_1x4 | angled / angled | front / front | 0.7 % (2.1) | – | 0/1 (depth marked image, −5.6) | 0.89 |
| skt_studio_rack | sketch / sketch | front / front | – | 5/5, plus the derived inset correct | 3/3 | 0.5 |
| skt_morris_chair_1904 | sketch / sketch | left / left | – | 7/9 (−33 % and −36 % on the brace heights) | caption value given (correct) | 0.95 |
| skt_ulm_stool | inspiration / **angled** | iso / iso | 0.8 % | – | depth assumed under the foreshortening rule | 0.56 |

## Worst errors and likely causes

1. **Container corner_fitting.width −24 % and height +11 %.** The fittings span only about 40–100 px. The measurer itself said the right edge was "hard to place, rail and dark recess next to it". The local scale came from a camera fit that needed an invented pixel-aspect factor of 1.13–1.165 to make the given length and height agree. Below about 100 px, a few pixels of edge error is 5–10 %.
2. **Morris brace heights −33 % and −36 %.** This is an interpretation error, not a reading error. The 14"/15" arrows were taken to end at the seat-rail line, and 5" was subtracted. The truth reading, that the brace itself sits at 14"/15", was written down as the alternative in pixel_evidence. Even so, the value was recorded as `given`. The skill has no "derived" source and no rule to ask when an arrow is ambiguous. The truth is also only medium confidence.
3. **EPAL photo: overall.width −15.5 %, corner_block.length −15.9 %, top_board.thickness −13.6 %, and every height 4–6 % low.**
   - The given scale (1200 mm) is itself the receding length.
   - All vertical sizes came through a chain of vanishing point, focal length (with the principal point assumed at the image centre) and depth, so one bias shifted them all low.
   - The width had a stated ±10 % sensitivity to the principal point.
   - The measurer's own top-edge vanishing points disagreed with the height-based ones (5845 vs 7420, and −1994 vs −2770). That was a clear sign the fit could not be trusted, but the values were still reported as `image`.
4. **Soda base.stand_diameter −14.6 % (marked `image`; the truth marks it not visible).** The stand ring's ends were in shadow against the log (±40 px by the measurer's own estimate), and the truth comes from a different can maker's REF value. This should have been `assumed`.
5. **Hidden frame depths +20 % and −27 %.** These were assumed from the moulding face width. They were correctly flagged, but they show that guesses for a single front view need a side view.
6. **EPAL bottom_board_middle −22 % (assumed).** It was copied from the visible outer board, but the middle board is a different, wider size. Copying a sibling is risky when the parts are not identical.

What the skill did well:
- KALLAX: a three-vanishing-point fit with an internal check (four compartments came out equal, and the panels summed to 1465) gave 0.3–2.1 %.
- LEGO: the pinhole fit gave 0–3.2 % on a 32 mm object.
- Ulm: the fit gave 0.8 %, where a plain ratio gave 357 mm (−10 %).

In every case where the measurer reported an internal consistency check and it passed, the values were good. Where the checks disagreed (EPAL, container), they were not.

## Signs of recalled rather than measured values

On the whole the measurers measured. The LEGO stud diameter (5.1 vs the standard 4.8), the soda stand ring (41 vs 48) and the container width (2420 vs 2438) are off from standard values in ways that recall would not produce. A few values sit suspiciously on the nominal number:
- **Soda body.diameter 66.** The plain ratio gives 64.5. A perspective correction partly written as "27*0.059 − … net +1.7 mm" then lands exactly on the industry 66 mm. px_consistency is 2.2 %. Possibly steered toward a known value.
- **LEGO stud.height 1.7.** The measurer's own pixels gave 1.7–1.8 and the fit gave 1.57, yet it reported exactly the LUGNET value. px_consistency is 18 %. Mild suspicion.
- **Rack panel_1u.height 43.7 (assumed) with 2 % claimed uncertainty.** This is close to the EIA clearance formula, so the 2 % reflects recall rather than a guess.
- **Frame picture sizes of exactly 500 / 703 / 500 (assumed).** The public `object` names contained "50x70 cm", "61x91 cm" and "42x147 cm", so the nominal sizes leaked to the measurer. Those assumed values are not evidence of skill. This is a fault in the test set: strip sizes from `object`, as was already done for the soda can.
  *Correction (checked after scoring): the measurers never saw `object`. Their prompt had only the image path, the given scale and the target descriptions, none of which contain these sizes, and `case.json` names carry no sizes. So there was no leak through the harness. The near-nominal guesses more likely came from recognising the products in the images.*

The px_consistency metric is not meaningful for perspective fits. EPAL's −88 % comes from px_scale_length being a height in pixels rather than the 1200 mm edge. Use it only on square-on cases, where it was about 0 % (genuinely measured).

## Coverage note

21 candidate objects were rejected:
- 3 standard objects with no authoritative source or no single-object photo (Rubik's cube, concrete block, brick).
- 2 angled-photo candidates with no sourced maker (IBC tote, jerrycan).
- 3 drawing candidates (Arduino, Raspberry Pi 5, Pi 4 PCB thickness).
- 8 IKEA products that only have three-quarter photos or too few specs, plus a Wikimedia Commons rate-limit.
- 5 sketches whose numbers don't add up or are missing.

Gaps in the test set:
- No straight_photos case with two views (front plus side), so "depth from another photo" was never tested.
- No credit card or coin used as the scale object.
- No HEIC input.
- Only one inspiration case, and its framing may not have reached the measurer.
- Two truths are soft: the Morris arrow endpoints, and the soda stand ring, which comes from a different maker. The KALLAX depth is labelled not-visible but is visible foreshortened.

## Proposed SKILL.md changes (each tied to evidence)

1. **Allow perspective fits, with guards.** In the angled_photo row, allow a vanishing-point or pinhole fit to give `image` values only if it reports a sensitivity range and passes an internal check: a known second dimension, equal repeated parts, or parts that sum correctly. If the range is over ±5 % or the checks disagree, mark the value `assumed` and ask.
   - Evidence: KALLAX, LEGO and Ulm passed their checks and landed within 0.3–3 %. EPAL and the container failed theirs and landed at −16 % and −24 %.
   - 6 of 13 measurers raised this issue.
2. **Warn that a plain ratio only holds at the scale edge's depth and direction.** Ulm: the plain ratio gave 357 mm against 395 truth. Soda: the plain ratio was 2.4 % low.
3. **Ask for a camera-facing scale if the given one recedes.** EPAL used the 1200 mm length as its scale and every value came out biased.
4. **Set a minimum feature size.** Features under about 100 px in a photo should be `assumed` or come with a ±15 % flag. Container fittings: −24 % and +11 %. EPAL boards at about 56 px: −14 %. LEGO stud diameter: +6 %.
5. **Replace the flat ±5 % with an uncertainty per value, and add a spec field for it.** Square-on product photos achieved under 1 %, and perspective fits ranged from ±8 to ±15 %. Nearly every measurer asked for this field.
6. **Make rounding depend on size, and keep exact unit conversions for given values.** Keep 0.1 mm for objects under about 50 mm (LEGO). Keep exact conversions such as 3.175 and 15.875 (Morris, rack).
7. **Add a `derived` source.** Use it for arithmetic on given values: the studio rack's 18 mm inset, the Morris brace heights (15 − 5), LEGO overall.height, and the EUR pallet's 42.5 mm gap. Also require asking when a dimension arrow's endpoint is ambiguous instead of picking one reading. Morris: −33 % and −36 %.
8. **For drawings and sketches, say written numbers always win, and flag mismatches.** Note that drawings may not be to scale (EUR pallet vertical +12 %, studio rack vertical, Morris "24 in" line drawn at about 15 in). Today the technical_drawing row says scaled sizes are `image` with no caveat.
9. **Numbers painted or printed on the object, and caption text, count as `given`.** The container's 8'6" mark and the Morris caption were both handled well. A volume label such as "355 mL" is not a dimension.
10. **Ask for the datum of annotated heights.** On the Pi drawing, Z= labels don't say whether they start at the board top or the board bottom.
11. **Multi-view images.** Pick the view that carries most of the dimensions, or allow a list. Allow one scale per view (Morris: 18.9 vs 20 px/in). The EUR drawing view miss came from this.
12. **Resolve the iso orientation rule against "image right at +X".** Raised by LEGO, the EPAL photo and Ulm.
13. **A single front view means every depth is `assumed`, and you should ask for a side view when depth matters.** Frame depths were off by +20 % and −27 %.
14. **Classify `inspiration` from the user's intent ("something like this"), not from the image.** The Ulm stool miss.
15. **Visible-but-uncertain features:** if an edge is in shadow or occluded by more than about ±20 px, mark the value `assumed`. Soda stand ring: −14.6 %.
16. **For hidden parts, copy a visible sibling only if the parts are known to be identical; otherwise ask.** EPAL middle bottom board: −22 %.
17. **Parts list:** name the hidden structure the object's function implies, such as rails in a rack, and mark absent faces explicitly. Studio rack recall was 0.5. Saying "no back panel" on KALLAX was good.
18. **Out of scope for step 1, but recurring in almost every case:** the spec vocabulary is too small. It needs holes and hole patterns, revolved shapes, frames with openings, a marker for hidden parts, grid naming (stud_1..8 ordering), and front/back stacking contacts.
19. **Test-harness fix, not a skill change:** remove nominal sizes from case `object` names (EDSBRUK, RÖDALM, KALLAX).

Overall, the skill is excellent at reading labels and handling drawings, very good on square-on photos, and honest about hidden values. Its weak point is angled photos, where the current rule ("anything foreshortened is assumed") is too strict to follow and gives no guard on the fits measurers fall back on.