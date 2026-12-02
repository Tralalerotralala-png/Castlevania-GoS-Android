# M5 HUD diagnostic reference (text only)

Historical diagnostic reference. Reuse its method for the [1.4.2 parity checks](../BUILDING.md#active-work-restore-141-behavior-in-142); the archived output is not a current pass.

This is the previously delivered owner handoff numerical reference, not a game shader patch. Run from the repository root:

```sh
python tools/hud_orientation.py --source 0 1 .25 --observed 1 0 .75 --expected 0 1 .25
python -m unittest discover -s tools -p test_hud_orientation.py -v
```

Use the actual same-unit source/observed/expected coordinates from one affected pass, not the synthetic example. Three numeric probes distinguish affine reflection from translation and reject a contradictory third point. Check atlas subrect origin (reflect within vMin+vMax), projection/clip origin, viewport and Canvas/SafeArea independently. Do not combine speculative global flips. Preserve correct controls, winding, clipping and touch hitboxes. Compile/link the actual matched GLES shader pair and ask for text-only owner confirmation on tutorial/stage/title.

No screenshots, media, private assets or device logs. No physical device, licensed editor, real shader compile or candidate APK was available here. 12 reference host fixtures do not establish visual correctness. See ACCELERATION_PLAN.md and issue #14 for acceptance.
