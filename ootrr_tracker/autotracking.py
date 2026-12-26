"""Archipelago autotracking of the PopTracker pack (`scripts/autotracking.lua`).

PopTracker connects to the room as a tracker (the "AP" button, manifest flag `ap`); the pack's Lua gets:
  - at the connection (clear handler): the slot data of the APWorld (`fill_slot_data`): the seed's resolved settings,
    its dungeon entrances and bosses, set on the tracker's setting items; items and checks are reset;
  - every item received (item handler, from index 0 at each connection): its Archipelago id -> the tracker's logic
    item, counted as `World.collect` does (an item with a level keeps the highest, another one adds 1);
  - every checked location (location handler): its id -> the map section, cleared;
  - the boss rewards, which are no Archipelago locations (the pre-fill puts them on the bosses; the slot data's
    `apootrr.fixed` says which boss holds which): given when the game owns them (the OoTRR bridge writes them to
    the room's data storage, `ap_logic.rewards_key`: {actor: true}, watched here), or when the boss's Heart
    Container is checked (bridges older than that, or another tracker's view); Link's Pocket at the connection when
    it is a start location (`skip_rauru`);
  - the items of the other start locations (`World.start_location_names`: Song from Impa and Zelda's Letter with
    open_door_of_time or skip_child_zelda), which the intro gives and Archipelago never sends: at the connection,
    from `apootrr.fixed`, their sections cleared.

Ids and names come from the randomizer's `data/archipelago.json` (`ap_logic.load_table`): an item is named after
its actor, a location after the randomizer's location, which is also the tracker's section (`$ootrr_loc|<index>`).

`add_to_pack(folder)` adds the autotracking to a pack that already exists (the hand-made one): its sections are read
from its `locations/locations.json`, the index -> location of its `scripts/logic.lua` from the LOCS comments.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from . import use_ootrr

use_ootrr()

from ootrr import ap_logic, keys as keys_mod  # noqa: E402
from ootrr.world import SKIP_CHILD_ZELDA  # noqa: E402

INIT_LINE = 'if Archipelago then ScriptHost:LoadScript("scripts/autotracking.lua") end'
LOC_RULE = re.compile(r"\$ootrr_loc\|(\d+)")
LOCS_COMMENT = re.compile(r"^\s*\{.*\},\s*-- (\d+) (.+?)\s*$")


def _lua_str(s: str) -> str:
    return json.dumps(s, ensure_ascii=False)


def item_table(gw, kinds: dict[str, str]) -> dict[int, tuple[str, int | None]]:
    """Archipelago item id -> (tracker code, level or None to add one). Items without a logic item (rupees,
    ammunition, maps...) are left out."""
    world = gw.max_world
    keys: dict[str, str] = {}
    for kd in gw.kds:
        keys[keys_mod.item_name(keys_mod.SMALL, kd.game)] = keys_mod.logic_name(keys_mod.SMALL, kd.name)
        if kd.boss_key:
            keys[keys_mod.item_name(keys_mod.BOSS, kd.game)] = keys_mod.logic_name(keys_mod.BOSS, kd.name)
    table = ap_logic.load_table()
    out: dict[int, tuple[str, int | None]] = {}
    for name, ap_id in table.item_ids.items():
        actor = table.actor(name)
        if actor in keys:
            code, level = keys[actor], None
        else:
            info = world.items.get(actor)
            if info is None or info.logic is None:
                continue
            code, level = info.logic, info.level
            if level is not None and any(actor in chain and len(chain) > 1 for chain in world.progressive):
                level = None  # one Archipelago name per chain (OOTRR 0.40.0): each copy received is the next step
        if code in kinds:
            out[ap_id] = (code, level)
    return out


def section_codes(locations: list[dict]) -> dict[int, str]:
    """Logic index -> PopTracker code of its section ("@<pin>/<section>"), from the pack's locations.json."""
    out: dict[int, str] = {}

    def walk(node: dict, path: str) -> None:
        full = f"{path}/{node['name']}" if path else node["name"]
        for sec in node.get("sections", []):
            m = LOC_RULE.search(json.dumps(sec.get("access_rules", [])))
            if m:
                out.setdefault(int(m.group(1)), f"@{full}/{sec['name']}")
        for child in node.get("children", []):
            walk(child, full)

    for node in locations:
        walk(node, "")
    return out


def location_table(names: dict[int, str], sections: dict[int, str]) -> dict[int, str]:
    """Archipelago location id -> section code."""
    index = {name: i for i, name in names.items()}
    table = ap_logic.load_table()
    return {ap_id: sections[index[name]] for name, ap_id in table.location_ids.items()
            if name in index and index[name] in sections}


LINKS_POCKET = "Links Pocket"


def start_tables(items: dict[int, tuple[str, int | None]], names: dict[int, str],
                 sections: dict[int, str]) -> dict[str, dict]:
    """actors: actor -> Archipelago id of its tracker item (`fixed` names items by actor); sections: start location
    (Song from Impa, HC Zeldas Letter) -> its section."""
    table = ap_logic.load_table()
    index = {name: i for i, name in names.items()}
    actors = {table.actor(name): ap_id for name, ap_id in table.item_ids.items() if ap_id in items}
    secs = {loc: sections[index[loc]] for loc in SKIP_CHILD_ZELDA if loc in index and index[loc] in sections}
    return {"actors": actors, "sections": secs}


def reward_tables(gw, names: dict[int, str], sections: dict[int, str]) -> dict[str, dict]:
    """codes: reward actor -> tracker code; hearts: Archipelago id of a boss's Heart Container -> the boss's reward
    location (same region); bosses: reward location -> its section."""
    world = gw.max_world
    table = ap_logic.load_table()
    index = {name: i for i, name in names.items()}
    codes = {a: world.items[a].logic for a in ap_logic.REWARD_ACTORS}
    hearts, bosses = {}, {}
    for loc in gw.locations:
        if loc.body.get("kind") != "reward":
            continue
        if loc.name in index and index[loc.name] in sections:
            bosses[loc.name] = sections[index[loc.name]]
        for heart in gw.locations:
            if heart.region == loc.region and heart.body.get("pickup") == "boss" and heart.name in table.location_ids:
                hearts[table.location_ids[heart.name]] = loc.name
    return {"codes": codes, "hearts": hearts, "bosses": bosses}


def build_lua(items: dict[int, tuple[str, int | None]], maxima: dict[str, int], locations: dict[int, str],
              sections: dict[int, str], rewards: dict[str, dict], start: dict[str, dict]) -> str:
    out = ["-- Archipelago autotracking, generated by ootrr_tracker (autotracking.py): do not edit, regenerate", ""]
    out.append("AP_ITEMS = {")
    for ap_id, (code, level) in sorted(items.items()):
        out.append(f"  [{ap_id}] = {{{_lua_str(code)}{', ' + str(level) if level is not None else ''}}},")
    out.append("}")
    codes = sorted({code for code, _ in items.values()})
    out.append("AP_MAX = {" + ", ".join(f"[{_lua_str(c)}] = {maxima.get(c, 1)}" for c in codes) + "}")
    out.append("AP_LOCATIONS = {")
    for ap_id, sec in sorted(locations.items()):
        out.append(f"  [{ap_id}] = {_lua_str(sec)},")
    out.append("}")
    out.append("AP_REWARD_CODES = {" + ", ".join(f"[{_lua_str(a)}] = {_lua_str(c)}"
                                               for a, c in rewards["codes"].items()) + "}")
    out.append("AP_BOSS_HEARTS = {" + ", ".join(f"[{i}] = {_lua_str(b)}"
                                              for i, b in sorted(rewards["hearts"].items())) + "}")
    out.append("AP_BOSS_SECTIONS = {")
    for boss, sec in rewards["bosses"].items():
        out.append(f"  [{_lua_str(boss)}] = {_lua_str(sec)},")
    out.append("}")
    out.append(f"AP_REWARDS_KEY = {_lua_str(ap_logic.rewards_key(0, 0).rsplit('_0_0', 1)[0])}")
    out.append(f"AP_LINKS_POCKET = {_lua_str(LINKS_POCKET)}")
    out.append("AP_SKIP_CHILD_ZELDA = {" + ", ".join(_lua_str(n) for n in SKIP_CHILD_ZELDA) + "}")
    out.append("AP_START_SECTIONS = {" + ", ".join(f"[{_lua_str(n)}] = {_lua_str(c)}"
                                                 for n, c in start["sections"].items()) + "}")
    out.append("AP_ACTOR_ITEMS = {")
    for actor, ap_id in sorted(start["actors"].items()):
        out.append(f"  [{_lua_str(actor)}] = {ap_id},")
    out.append("}")
    out.append("AP_SECTIONS = {")
    for _, sec in sorted(sections.items()):
        out.append(f"  {_lua_str(sec)},")
    out.append("}")
    return "\n".join(out) + "\n" + LUA_RUNTIME


LUA_RUNTIME = r"""
local ap_index = -1
local ap_fixed = {}      -- reward location -> reward actor (slot data: apootrr.fixed)
local ap_key = nil       -- data storage key of the owned rewards
local ap_collect

local function same(a, b)
  if type(a) == "number" or type(b) == "number" then return tonumber(a) == tonumber(b) end
  return a == b
end

-- the seed's settings (slot data of the APWorld) on the setting items
local function ap_settings(slot)
  if type(slot) ~= "table" or type(slot.settings) ~= "table" then return end
  local vals = {}
  for k, v in pairs(slot.settings) do vals[k] = v end
  for _, code in pairs(PRE) do vals[code] = false end  -- no pre-completed dungeon in a multiworld
  local entrances = type(slot.entrances) == "table" and slot.entrances or {}
  for name, e in pairs(ENTRANCES) do vals[e.code] = entrances[name] or name end
  local bosses = type(slot.bosses) == "table" and slot.bosses or {}
  for door, b in pairs(BOSSES) do vals[b.code] = bosses[door] or door end
  local tricks = "," .. tostring(vals.tricks or "") .. ","  -- "a,b": the trick toggles
  for _, s in ipairs(SETTING_ITEMS) do
    local trick = s[1]:match("^trick_(.+)$")
    if trick then vals[s[1]] = tricks:find("," .. trick .. ",", 1, true) ~= nil end
  end
  for _, s in ipairs(SETTING_ITEMS) do
    local v = vals[s[1]]
    local o = Tracker:FindObjectForCode("setting_" .. s[1])
    if o and v ~= nil then
      if s[2] == "bool" then o.Active = v == true
      elseif s[2] == "int" then o.AcquiredCount = tonumber(v) or 0
      else
        for i, x in ipairs(s[3]) do
          if same(x, v) then o.CurrentStage = i - 1 end
        end
      end
    end
  end
end

-- a boss reward owned: its item, and its boss's section cleared
local function ap_reward(actor)
  local code = AP_REWARD_CODES[actor]
  local o = code and Tracker:FindObjectForCode(code)
  if o then o.Active = true end
  for boss, a in pairs(ap_fixed) do
    if a == actor and AP_BOSS_SECTIONS[boss] then
      local s = Tracker:FindObjectForCode(AP_BOSS_SECTIONS[boss])
      if s then s.AvailableChestCount = 0 end
    end
  end
end

local function ap_rewards(key, value)
  if key ~= ap_key or type(value) ~= "table" then return end
  for actor, owned in pairs(value) do
    if owned then ap_reward(actor) end
  end
end

function ap_clear(slot)
  ap_index = -1
  for _, code in ipairs(CODES) do
    local o = Tracker:FindObjectForCode(code)
    if o then
      if KIND[code] == "progressive" then o.CurrentStage = 0
      elseif KIND[code] == "consumable" then o.AcquiredCount = 0
      else o.Active = false end
    end
  end
  for _, code in ipairs(AP_SECTIONS) do
    local o = Tracker:FindObjectForCode(code)
    if o then o.AvailableChestCount = o.ChestCount end
  end
  ap_settings(slot)
  ap_fixed = {}
  local data = type(slot) == "table" and slot.apootrr
  if type(data) == "table" and type(data.fixed) == "table" then
    for loc, actor in pairs(data.fixed) do
      if AP_REWARD_CODES[actor] then ap_fixed[loc] = actor end
    end
  end
  -- Link's Pocket is a start location when Rauru is skipped (logic.lua: skip_rauru)
  local s = type(slot) == "table" and type(slot.settings) == "table" and slot.settings or {}
  if (s.skip_cutscenes == "safe" or (s.shuffle_rewards ~= nil and s.shuffle_rewards ~= "vanilla"))
      and ap_fixed[AP_LINKS_POCKET] then
    ap_reward(ap_fixed[AP_LINKS_POCKET])
  end
  -- the other start locations (World.start_location_names): given by the intro, never sent by Archipelago
  local fixed = type(data) == "table" and type(data.fixed) == "table" and data.fixed or {}
  if s.open_door_of_time == true or s.skip_child_zelda == true then
    for _, loc in ipairs(AP_SKIP_CHILD_ZELDA) do
      local actor = fixed[loc]
      if actor and AP_ACTOR_ITEMS[actor] then ap_collect(AP_ITEMS[AP_ACTOR_ITEMS[actor]]) end
      local sec = AP_START_SECTIONS[loc] and Tracker:FindObjectForCode(AP_START_SECTIONS[loc])
      if sec then sec.AvailableChestCount = 0 end
    end
  end
  -- the rewards the game owns (OoTRR's bridge writes them to the data storage)
  ap_key = string.format("%s_%d_%d", AP_REWARDS_KEY, Archipelago.TeamNumber or 0, Archipelago.PlayerNumber or 0)
  if Archipelago.SetNotify then
    Archipelago:SetNotify({ap_key})
    Archipelago:Get({ap_key})
  end
end

-- World.collect: an item with a level keeps the highest, another one adds 1
ap_collect = function(it)
  if not it then return end
  local code, level = it[1], it[2]
  local o = Tracker:FindObjectForCode(code)
  if not o then return end
  local max = AP_MAX[code] or 1
  if KIND[code] == "progressive" then
    o.CurrentStage = math.min(level and math.max(o.CurrentStage, level) or o.CurrentStage + 1, max)
  elseif KIND[code] == "consumable" then
    o.AcquiredCount = math.min(level and math.max(o.AcquiredCount, level) or o.AcquiredCount + 1, max)
  else
    o.Active = true
  end
end

function ap_item(index, item_id, item_name, player)
  if index <= ap_index then return end
  ap_index = index
  ap_collect(AP_ITEMS[item_id])
end

function ap_location(location_id, location_name)
  local code = AP_LOCATIONS[location_id]
  if not code then return end
  local o = Tracker:FindObjectForCode(code)
  if o then o.AvailableChestCount = 0 end
  -- the boss's Heart Container: the boss is beaten, its reward is (or is about to be) owned
  local boss = AP_BOSS_HEARTS[location_id]
  if boss and ap_fixed[boss] then ap_reward(ap_fixed[boss]) end
end

Archipelago:AddClearHandler("ootrr clear", ap_clear)
Archipelago:AddItemHandler("ootrr item", ap_item)
Archipelago:AddLocationHandler("ootrr location", ap_location)
if Archipelago.AddRetrievedHandler then
  Archipelago:AddRetrievedHandler("ootrr rewards", ap_rewards)
  Archipelago:AddSetReplyHandler("ootrr rewards", function(key, value, old) ap_rewards(key, value) end)
end
"""


def generated_lua(gw, kinds: dict[str, str], maxima: dict[str, int], locations: list[dict]) -> str:
    """autotracking.lua of the generated pack (section index = gw.locations order)."""
    names = {i: loc.name for i, loc in enumerate(gw.locations, 1)}
    sections = section_codes(locations)
    items = item_table(gw, kinds)
    return build_lua(items, maxima, location_table(names, sections), sections, reward_tables(gw, names, sections),
                     start_tables(items, names, sections))


def manifest_with_ap(manifest: dict) -> dict:
    """The Archipelago game's name (PopTracker connects with it) and the `ap` flag on every variant."""
    manifest = dict(manifest, game_name=ap_logic.GAME)
    variants = {}
    for uid, v in manifest.get("variants", {}).items():
        flags = list(v.get("flags", []))
        if "ap" not in flags:
            flags.append("ap")
        variants[uid] = dict(v, flags=flags)
    manifest["variants"] = variants
    return manifest


def add_to_pack(folder: Path | str) -> list[str]:
    """Adds (or refreshes) the autotracking of an existing unzipped pack: writes scripts/autotracking.lua, adds its
    line to scripts/init.lua and the `ap` flag to the manifest. Nothing else is touched. Returns warnings."""
    from .poptracker import GenericWorld, build_items, item_maxima, load_map

    folder = Path(folder)
    logic = (folder / "scripts" / "logic.lua").read_text(encoding="utf-8")
    names: dict[int, str] = {}
    for line in logic.splitlines():
        m = LOCS_COMMENT.match(line)
        if m:
            names[int(m.group(1))] = m.group(2)
    if not names:
        raise ValueError(f"{folder}: no LOCS comments (-- <index> <location>) in scripts/logic.lua")
    kind_line = next((l for l in logic.splitlines() if l.startswith("KIND = {")), "")
    pack_kinds = dict(re.findall(r'\["([^"]+)"\] = "([^"]+)"', kind_line))
    locations = json.loads((folder / "locations" / "locations.json").read_text(encoding="utf-8"))

    gw = GenericWorld(groups=load_map()["groups"])
    maxima = item_maxima(gw)
    _, kinds = build_items(gw, maxima, {})
    warnings = [f"item {c}: {k} in the pack, {kinds.get(c)} in the generator"
                for c, k in pack_kinds.items() if kinds.get(c) not in (None, k)]
    sections = section_codes(locations)
    loc_table = location_table(names, sections)
    table = ap_logic.load_table()
    missing = [n for n in table.location_ids if table.location_ids[n] not in loc_table]
    if missing:
        warnings.append(f"{len(missing)} Archipelago locations without a section: {', '.join(missing[:5])}...")
    items = {i: v for i, v in item_table(gw, pack_kinds or kinds).items()}
    lua = build_lua(items, maxima, loc_table, sections, reward_tables(gw, names, sections),
                    start_tables(items, names, sections))
    (folder / "scripts" / "autotracking.lua").write_text(lua, encoding="utf-8", newline="\n")

    init_path = folder / "scripts" / "init.lua"
    init = init_path.read_text(encoding="utf-8")
    if INIT_LINE not in init:
        init_path.write_text(init.rstrip("\n") + "\n\n-- Archipelago autotracking\n" + INIT_LINE + "\n",
                             encoding="utf-8", newline="\n")
    man_path = folder / "manifest.json"
    manifest = json.loads(man_path.read_text(encoding="utf-8"))
    man_path.write_text(json.dumps(manifest_with_ap(manifest), indent=1, ensure_ascii=False) + "\n",
                        encoding="utf-8", newline="\n")
    return warnings
