# OOTRR-Tracker

A [PopTracker](https://github.com/black-sliver/PopTracker) map tracker for
[OoTRR](https://github.com/ItZPomme/OOTRR), the randomizer for *The Legend of Zelda: Ocarina of Time* (Switch 2
remake).

The pack is generated from the randomizer's own data and logic, so it follows the randomizer exactly:

- the rules of `ootrr/data/**.json` are translated to Lua, with the same child / adult region search as the
  generator (settings, dungeon keys and spawn exits included);
- key counts follow the key settings: vanilla keys are counted as their chests come in reach (nothing to mark),
  shuffled keys are the key items of the tracker, removed keys ask nothing;
- every kind of check of the randomizer: chests, ground items and keys, Gold Skulltulas, House of Skulltula rewards,
  scrubs, shops, gifts, songs, pots, crates, grass and rocks (each shown only with its setting);
- a schematic map of Hyrule is drawn by the generator (a box and a pin per region, dungeons split into several
  regions in one box, lines for the exits); region positions are in [`ootrr_tracker/tracker_map.json`](ootrr_tracker/tracker_map.json);
- icons are drawn too (5x7 pixel font). **No game file is used.**
- **Archipelago autotracking**: connected to the room, the tracker sets the seed's settings, marks the items you
  receive and clears the checks you make (below).

One pack works for every seed and every settings: the settings are items of the tracker.

## Requirements

- Python 3.10+
- an OOTRR checkout (the generator imports its `ootrr` package), and its requirements
  (`python -m pip install -r requirements.txt` in OOTRR)
- optional, for the Lua logic test: `python -m pip install lupa`

Where OOTRR is looked up, in this order:

1. `--ootrr PATH` on the command line;
2. the `OOTRR_PATH` environment variable;
3. an `OOTRR` folder next to this repository;
4. an `ootrr` package that is already importable (e.g. `pip install -e` of OOTRR).

The simplest setup is to clone both repositories side by side:

```bash
git clone https://github.com/ItZPomme/OOTRR
git clone https://github.com/ItZPomme/OOTRR-Tracker
cd OOTRR-Tracker
```

## Usage

```bash
python -m ootrr_tracker                     # output/OoTRR-tracker/ and output/OoTRR-tracker.zip
python -m ootrr_tracker --install           # also copies the zip into Documents/PopTracker/packs
python -m ootrr_tracker --ootrr ../OOTRR    # read another OOTRR checkout
python -m ootrr_tracker --out DIR           # other output folder
python -m ootrr_tracker --autotrack-pack "%USERPROFILE%/Documents/PopTracker/packs/OoTRR-tracker"
```

`--autotrack-pack FOLDER` only adds (or refreshes) the Archipelago autotracking of a pack that is already unzipped,
such as a hand-made one: it writes `scripts/autotracking.lua` (sections found by their `$ootrr_loc|N` rule, the
index of each location read from the LOCS comments of its `scripts/logic.lua`), adds its line to `scripts/init.lua`
and the `ap` flag to `manifest.json`. Nothing else is changed. Run it again after porting the pack's logic.

`--install` copies `OoTRR-tracker.zip` into `Documents/PopTracker/packs` (restart PopTracker or use Reload).
Regenerate the pack only when the randomizer's data changes (a new OOTRR version).

## In PopTracker

1. Open the pack "OoTRR Map Tracker".
2. **Settings tab**: set the seed's settings (click a setting to change its value: toggles, choices, counts). The
   logic reads them, and a location only shows on the map when it is a check with those settings (dungeon keys,
   Skulltulas, shops, scrubs, gifts…). Start locations are hidden.
   - **Pre-completed dungeons**: switch on the dungeons the seed pre-completed (the spoiler or the game tells which):
     their boss reward location and their checks are hidden, their keys and boss-clear events are given.
   - **Tricks**: switch on the tricks the seed allows in its logic (setting `tricks`; Archipelago autotracking sets
     them).
   - **Dungeon entrances** (with `shuffle_dungeon_entrances` on): click an entrance until it shows the dungeon you
     found behind it. An entrance left on its own dungeon is assumed unshuffled.
   - **Bosses** (with `shuffle_bosses` on): click a boss door until it shows the boss you found behind it (Archipelago
     autotracking sets them).
3. Click your items as you find them. Pins turn green when a check is in logic.

The settings are saved with PopTracker's state, like the items.

### Archipelago autotracking

Click the grey **AP** at the top of PopTracker and give the room's address (`archipelago.gg:38281`), your slot name
and the password. Once connected:

- the **settings** are those of the seed (the APWorld's slot data), dungeon entrances included; pre-completed
  dungeons are off (not supported in a multiworld);
- every **item** you receive is marked, from your world or another one (counted as the randomizer does: one more
  step for each copy of a progressive item - Hookshot, bomb bag, bow, Strength, scale, magic, ocarina, since OOTRR
  0.40.0 gives each chain a single Archipelago name -, one more key...);
- every **check** you make is cleared on the map, whatever its item;
- the **boss rewards** (stones and medallions) are marked too, with their boss cleared on the map. They are no
  Archipelago locations (OoTRR's pre-fill puts them on the bosses; the slot data says which boss holds which), so
  the tracker learns them two ways: OoTRR's bridge reads the game's `IsGet` flags of the rewards and writes the
  owned ones to the room's data storage (`ootrr_rewards_<team>_<slot>`, OOTRR newer than 0.30.0), which the tracker
  watches; and the boss's Heart Container checked means the boss is beaten (works with any bridge, when
  `shuffle_hearts` is `all`). Link's Pocket is given at the connection when it is a start location;
- the items of the **start locations** (Song from Impa and Zelda's Letter with Open Door of Time or Skip Child
  Zelda): the intro gives them and Archipelago never sends them, so the tracker takes them from the slot data at the
  connection, their sections cleared.

Everything is set again at each connection, from the server.

`scripts/autotracking.lua` holds the tables: Archipelago id -> tracker item (`World.collect`: a level keeps the
highest, another item adds one; an item of a progressive chain always adds one), Archipelago id -> map section (the location's name is the section's), the boss
rewards (reward -> tracker item, boss Heart Container -> boss, boss -> section). Ids come
from OOTRR's `ootrr/data/archipelago.json`. The manifest's `game_name` is the Archipelago game, `Ocarina of Time
Remake`, which PopTracker uses to connect.

Known difference with the generator: the child is assumed to use every marked item. The generator keeps items
found as adult away from the child until he can travel back in time, which only matters with `free_time_travel`
off.

## Tests

```bash
python -m unittest discover -s tests
```

- pack consistency: every image is in the pack, every item is in the layout, every location of a world with every
  check on has a section;
- with `lupa` installed: on random settings, the Lua logic shows the same checks as `World` and finds the same ones
  reachable (events included) as the generator's `search.State`,
  for every mode of the key settings, with pre-completed dungeons and drawn dungeon entrances;
- autotracking: every Archipelago location has a section and every item of the logic a tracker item; with `lupa`,
  the handlers run on a fake PopTracker (settings from slot data, items received twice, checks, a new connection).

## Layout

| Path | Role |
|---|---|
| `ootrr_tracker/poptracker.py` | Pack generator: items, settings, Lua logic, map, layouts |
| `ootrr_tracker/autotracking.py` | Archipelago autotracking (`scripts/autotracking.lua`), `--autotrack-pack` |
| `ootrr_tracker/tracker_map.json` | Map layout: grid cell size, groups of regions, a position per box |
| `ootrr_tracker/__init__.py` | Finds the OOTRR checkout and puts it on `sys.path` |
| `tests/test_poptracker.py` | Tests |

A region missing from `tracker_map.json` is still placed (a warning names it); add it to the layout to choose its
place.
