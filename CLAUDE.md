# OOTRR-Tracker

PopTracker pack generator for OoTRR (the randomizer, a sibling checkout `../OOTRR`). The pack is generated from the
randomizer's own data and logic; see `README.md` for usage. Python 3.10+, `lupa` optional (Lua logic tests).

## Commands

```bash
python -m ootrr_tracker --out DIR                 # generate a pack + zip (default output/, gitignored)
python -m ootrr_tracker --autotrack-pack FOLDER   # add/refresh the Archipelago autotracking of an unzipped pack
python -m unittest discover -s tests              # ~50 s with lupa
```

Never generate into `output/OoTRR-tracker` by accident: that folder is a working copy of the hand-made pack (below).

## Code

- `ootrr_tracker/poptracker.py`: generator (items, settings, Lua logic, schematic map, layouts).
- `ootrr_tracker/autotracking.py`: Archipelago autotracking (`scripts/autotracking.lua`) and `--autotrack-pack`.
- `ootrr_tracker/__init__.py`: finds the OOTRR checkout (`--ootrr`, `OOTRR_PATH`, `../OOTRR`, installed package).
- Ids and item names come from OOTRR's `ootrr/data/archipelago.json`; the tests read them, so an OOTRR rename
  breaks a test before it breaks a pack.

## Releases

- The version follows OOTRR's `__version__`; a pack-only release adds a 4th digit (0.32.2.1). Tag `vX.Y.Z`, GitHub
  release "OoTRR Map Tracker X.Y.Z" with two assets:
  - `OoTRR-tracker.zip`: the generated pack (schematic map);
  - `OoTRR-tracker-maps.zip`: the hand-made map pack zipped at its root, manifest renamed "OoTRR Map Tracker (maps)",
    `package_uid` `ootrr_map_tracker_maps` (so both can be installed).
- The release notes list the logic changes since the last release.

## The hand-made map pack (never regenerate over it)

`Documents/PopTracker/packs/OoTRR-tracker/` (the folder, not a zip) is hand-customised: real maps per area and
dungeon floor, replaced icons, `layouts/tabs.json`, one pin per check placed by hand. It has the same `package_uid` as the
generated zip, so it looks like an old unzipped copy: do not delete it or copy the generated pack over it.
`output/OoTRR-tracker` is a gitignored working copy for moving pins by hand.

To port it to a new OOTRR version:

1. Back it up (`output/custom-pack-backup-<date>`, gitignored).
2. Generate the pack at the OOTRR commit of the last port and at the new one (`git worktree add` + `--ootrr`); the
   old one must give a byte-identical `logic.lua` (checks the reference commit). Last port: OOTRR 0.49.1
   (commit a420e1c; the 0.41.0 one was 3de1d37). Settings added by a version bring new images: copy the missing ones.
3. Replace `scripts/logic.lua` (and items / settings if they changed) and bump the manifest version; keep maps,
   icons, tabs, `init.lua`.
4. Re-point each pin's `$ootrr_loc|N` / `$ootrr_vis|N` / `$ootrr_region_vis|N|N` / `$ootrr_list_vis|...` index. Pair
   checks by chest hash (`hashes` in `ootrr/data/world/*.json`, `hash` in `keys.json`) between the two commits, not
   by name (names get swapped; some were renamed, e.g. HF Grotto Chest 1 -> LH Grotto Chest 1). The index -> name of
   a port is in the `-- N name` comments of the `LOCS` table of its `logic.lua`.
5. New checks get a pin: next to a sibling check for dungeons, or in the region's `<Region>: New checks` pin
   (placed 14 px before the auto pins `Pots`/`Crates`/`Grass`/`Rocks`, which are generated, not hand placed).
6. Run `--autotrack-pack` on the folder again (keeps the manifest's `ap` flag and `game_name`).
7. Check: every `LOCS` index is on exactly one pin, section names equal the `LOCS` names, every section has an
   Archipelago id; then build `OoTRR-tracker-maps.zip`.

## Gotchas

- Since OOTRR 0.40.0 every progressive chain (Hookshot, bomb bag, bow, slingshot, Strength, scale, magic, ocarina)
  has one Archipelago name: each copy received is the next step, so autotracking adds one instead of keeping the
  highest level.
- Archipelago always plays with `skip_cutscenes = safe`, so Link's Pocket is a start location in autotracking.
