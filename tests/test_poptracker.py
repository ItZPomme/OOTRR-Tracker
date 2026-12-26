"""PopTracker pack (ootrr_tracker): pack consistency, and the Lua logic against World / search.State on
random settings when the optional `lupa` module (Lua in Python) is installed."""

import json
import random
import unittest
from collections import Counter

from ootrr_tracker import poptracker as pt  # first: puts the OOTRR checkout on sys.path
from ootrr import bosses as bosses_mod, entrances as entrances_mod, precompleted as precompleted_mod, settings as settings_mod
from ootrr.search import State
from ootrr.starting import resolve
from ootrr.world import World

try:
    from lupa import LuaRuntime
except ImportError:  # optional: pip install lupa
    LuaRuntime = None

GW = None
FILES = None


def pack():
    global GW, FILES
    if GW is None:
        GW = pt.GenericWorld(groups=pt.load_map()["groups"])
        FILES = pt.build_pack(GW)
    return GW, FILES


class PackTest(unittest.TestCase):
    def test_pack_is_consistent(self):
        gw, files = pack()
        items = json.loads(files["items/items.json"]) + json.loads(files["items/settings.json"])
        codes = set()
        for item in items:
            for img in [item.get("img")] + [s["img"] for s in item.get("stages", [])]:
                if img:
                    self.assertIn(img, files)
            codes.add(item.get("codes") or item["stages"][0]["codes"])
        layout = json.dumps(json.loads(files["layouts/tracker.json"]))
        for code in codes:
            self.assertIn(f'"{code}"', layout)
        sections = [s["name"] for loc in json.loads(files["locations/locations.json"]) for s in loc["sections"]]
        self.assertEqual(sections, [loc.name for loc in gw.locations])
        self.assertEqual(len(set(sections)), len(sections))
        # every location of a world with every check on is in the pack
        world = World(settings_mod.build(dict(pt.MAX_SETTINGS, shuffle_skulltulas="all", shuffle_shops="4",
                                              key_locations="ground", skulltula_reward_100=True,
                                              **{s: "all" for s in pt.BREAKABLE_FILES})))
        self.assertLessEqual(set(world.locations), set(sections))


def random_settings(rng, table, forced):
    while True:
        cfg = {}
        for name, kind, values in table:
            if kind == "bool":
                cfg[name] = rng.random() < 0.5
            elif kind == "enum":
                cfg[name] = rng.choice(values)
        cfg.update(forced)
        for name, kind, _ in table:
            if kind == "int":
                condition = next((c for c, count in settings_mod.COUNT_SETTINGS.items() if count == name), None)
                lo, hi = settings_mod.INT_RANGES.get(name, (0, settings_mod.COUNT_LIMITS.get(cfg.get(condition), 20)))
                cfg[name] = rng.randint(lo, hi)
        real = {k: v for k, v in cfg.items() if k in settings_mod.SETTINGS}  # without the tracker's own settings
        real["tricks"] = [t for t in settings_mod.tricks() if cfg.get(pt.TRICK_PREFIX + t)]
        try:
            settings = settings_mod.build(resolve(settings_mod.build(real), 0))
        except settings_mod.SettingsError:
            continue
        # pre-completed dungeons: the tracker's toggles (the seed draws them from precompleted_dungeons)
        settings[precompleted_mod.MASK] = sum(1 << i for i, d in enumerate(precompleted_mod.dungeons())
                                              if cfg.get(pt.precompleted_setting(d)))
        return cfg, settings


@unittest.skipIf(LuaRuntime is None, "lupa not installed")
class LuaLogicTest(unittest.TestCase):
    """With random settings, the generated Lua shows the same checks as World and finds the same ones reachable
    as search.State (child using every item)."""

    @staticmethod
    def oracle(world, inv):
        st = State(world)
        st.items, st.child_items, st.can_return = Counter(inv), Counter(inv), True
        while True:
            st.expand()
            new = [ev for ev in world.events if not st.items[ev.name] and st._event_ready(ev)]
            if not new:
                return st
            for ev in new:
                st.items[ev.name] += 1
                st.child_items[ev.name] += 1

    def test_same_as_python(self):
        gw, files = pack()
        maxima = pt.item_maxima(gw)
        rng = random.Random(11)
        lua = LuaRuntime()
        inv: dict[str, int] = {}
        cfg: dict = {}

        def find(_self, code):
            if code.startswith(pt.SETTING_PREFIX):
                name = code[len(pt.SETTING_PREFIX):]
                v = cfg[name]
                stage = values[name].index(v) if name in values else 0
                return lua.table_from({"Active": v is True, "AcquiredCount": v if type(v) is int else 0,
                                       "CurrentStage": stage})
            n = inv.get(code, 0)
            return lua.table_from({"Active": n > 0, "CurrentStage": n, "AcquiredCount": n})

        lua.globals().Tracker = lua.table_from({"FindObjectForCode": find})
        lua.execute(files["scripts/logic.lua"].decode())
        table = [(s[1], s[2], list(s[3].values()) if s[3] else None) for s in lua.globals().SETTING_ITEMS.values()]
        values = {name: vals for name, kind, vals in table if kind == "enum"}
        # every small key mode with every Ganon's Castle boss key mode, and every boss key mode
        # (the key settings are fixed in the tracker, see FIXED_SETTINGS: only Ganon's Castle boss key varies)
        modes = [dict(pt.FIXED_SETTINGS, ganon_boss_key=g) for g in values["ganon_boss_key"]] * 4
        for forced in modes:
            raw, settings = random_settings(rng, table, forced)
            cfg.clear()
            cfg.update(raw)
            world = World(settings)
            # dungeon entrances: a drawn mapping, set on the tracker's entrance settings
            mapping = entrances_mod.draw(rng) if settings["shuffle_dungeon_entrances"] else {}
            world.set_entrances(mapping)
            for e in gw.entrances:
                cfg[pt.entrance_setting(e)] = mapping.get(e, e)
            kept = [d for d in gw.precompleted if raw.get(pt.precompleted_setting(d))]
            mapping = bosses_mod.draw(rng, kept) if settings["shuffle_bosses"] else {}
            world.set_bosses(mapping)
            for d in gw.bosses:
                cfg[pt.boss_setting(d)] = mapping.get(d, d)
            shown = {gw.locations[i - 1].name for i in range(1, len(gw.locations) + 1)
                     if lua.globals().ootrr_vis(str(i))}
            junk = {l.name for l in world.precompleted_locations()}  # hidden: nothing to check there
            expected = {l.name for l in world.locations.values()
                        if l.shuffle and l.region != World.ROOT and l.name not in junk}
            # songs, boss rewards and key chests are always shown, whatever the settings: compared apart
            always = {l.name for l in gw.locations
                      if l.key or l.body.get("kind") in ("song", "reward") or l.body.get("dungeon_item")}
            # Biggoron is only a check with the adult trade quest
            self.assertEqual("DMT Biggoron" in shown, bool(settings["adult_trade_sequence"]), raw)
            always.add("DMT Biggoron")
            self.assertEqual(shown - always, expected - always, raw)
            chests = {l.name for l in gw.locations if l.key
                      and not raw.get("precompleted_" + (l.dungeon or "").replace(" ", "_"))} - junk
            self.assertLessEqual(chests, shown, raw)
            index = {loc.name: i for i, loc in enumerate(gw.locations, 1)}
            for _ in range(10):
                density = rng.random() ** 0.5  # dense inventories reach the dungeons
                inv.clear()
                inv.update({c: rng.randint(1, n) for c, n in maxima.items() if rng.random() < density})
                gated = {k: v for k, v in inv.items() if v and world.items and k in world.logic_items
                         and not (k in gw.gates and ((gw.gates[k] == "hearts" and "hearts" not in (settings["bridge"],
                                                                                          settings["ganon_boss_key"]))
                                                     or (gw.gates[k] == "trade"
                                                         and not settings["adult_trade_sequence"])))}
                st = self.oracle(world, gated)
                for name in expected:
                    self.assertEqual(st.can_reach(world.locations[name]),
                                     lua.globals().ootrr_loc(str(index[name])), (raw, name, inv))
                for ev in world.events:  # vanilla keys, trials, Triforce...
                    self.assertEqual(st.items[ev.name] > 0, lua.globals().ev(ev.name), (raw, ev.name, inv))


@unittest.skipIf(LuaRuntime is None, "lupa not installed")
class PlantedBeansTest(unittest.TestCase):
    """With planted_beans, adult Link reaches the leaf platform checks without buying any magic bean."""

    def test_bean_checks(self):
        gw, files = pack()
        # no bomb bag: the bean seller of Zora's River (event Magic_Bean) is out of reach
        inv = {c: n for c, n in pt.item_maxima(gw).items() if c != "Bomb_Bag"}
        planted = [False]

        def find(_self, code):
            if code.startswith(pt.SETTING_PREFIX):
                if code != pt.SETTING_PREFIX + "planted_beans":
                    return None  # default
                return lua.table_from({"Active": planted[0]})
            n = inv.get(code, 0)
            return lua.table_from({"Active": n > 0, "CurrentStage": n, "AcquiredCount": n})

        beans = {loc.name: i for i, loc in enumerate(gw.locations, 1)
                 if "_Bean_Planted" in str(loc.body.get("rule"))}
        self.assertIn("LW Bean Chest", beans)
        self.assertIn("Graveyard Freestanding PoH", beans)
        # other ways than the leaf (scarecrow, the Water Temple completed)
        other_way = {"LH Adult Fishing", "LH Freestanding PoH"}
        for on in (False, True):
            planted[0] = on
            lua = LuaRuntime()
            lua.globals().Tracker = lua.table_from({"FindObjectForCode": find})
            lua.execute(files["scripts/logic.lua"].decode())
            for name, i in beans.items():
                if on or name not in other_way:
                    self.assertEqual(lua.globals().ootrr_loc(str(i)), on, (name, on))


class AutotrackingTest(unittest.TestCase):
    def test_every_archipelago_id_is_mapped(self):
        from ootrr import ap_logic
        gw, files = pack()
        _, kinds = pt.build_items(gw, pt.item_maxima(gw), {})
        table = ap_logic.load_table()
        lua = files["scripts/autotracking.lua"].decode()
        for name, ap_id in table.location_ids.items():
            self.assertIn(f"[{ap_id}] = ", lua, name)
        items = pt.autotracking.item_table(gw, kinds)
        world = gw.max_world
        for name, ap_id in table.item_ids.items():
            info = world.items.get(table.actor(name))
            if ap_id not in items:  # only items the logic does not use
                self.assertTrue(info is not None and info.logic is None, name)
        manifest = json.loads(files["manifest.json"])
        self.assertEqual(manifest["game_name"], ap_logic.GAME)
        self.assertIn("ap", manifest["variants"]["map"]["flags"])
        self.assertIn(pt.autotracking.INIT_LINE, files["scripts/init.lua"].decode())

    @unittest.skipIf(LuaRuntime is None, "lupa not installed")
    def test_handlers(self):
        from ootrr import ap_logic
        gw, files = pack()
        table = ap_logic.load_table()
        lua = LuaRuntime()
        objects = {}

        def find(_self, code):
            if code not in objects:
                objects[code] = lua.table_from({"Active": False, "CurrentStage": 0, "AcquiredCount": 0,
                                                "ChestCount": 1, "AvailableChestCount": 1})
            return objects[code]

        handlers = {}

        def add(kind):
            return lambda _self, _name, fn: handlers.__setitem__(kind, fn)

        lua.globals().Tracker = lua.table_from({"FindObjectForCode": find})
        asked = []
        lua.globals().Archipelago = lua.table_from({
            "AddClearHandler": add("clear"), "AddItemHandler": add("item"), "AddLocationHandler": add("location"),
            "AddRetrievedHandler": add("retrieved"), "AddSetReplyHandler": add("setreply"),
            "SetNotify": lambda _self, keys: asked.append(("notify", list(keys.values()))),
            "Get": lambda _self, keys: asked.append(("get", list(keys.values()))),
            "TeamNumber": 0, "PlayerNumber": 3})
        lua.execute(files["scripts/logic.lua"].decode())
        lua.execute(files["scripts/autotracking.lua"].decode())
        settings = ap_logic.resolve_settings({"ganon_boss_key": "stones", "ganon_boss_key_count": 2, "shuffle_shops": "4",
                                              "open_door_of_time": False, "skip_child_zelda": False,
                                              "bridge": "medallions", "bridge_count": 4,
                                              "shuffle_dungeon_entrances": True, "tricks": "botw_lensless"}, 7)
        settings["skip_cutscenes"] = "none"  # Archipelago forces "safe" (below); "none" is the vanilla start
        fixed = {"Queen Gohma": "Item_Medal_Water", "Morpha": "Item_Stone_Forest", "Links Pocket": "Item_Medal_Light",
                 "Kak Some Song": "Item_Melody_StormSong", "Song from Impa": "Item_Melody_FireBolero",
                 "HC Zeldas Letter": "Item_ZeldaLetter"}
        slot = lua.table_from({"settings": lua.table_from(settings),
                               "entrances": lua.table_from({"Deku Tree": "Jabu Jabus Belly",
                                                            "Jabu Jabus Belly": "Deku Tree"}),
                               "bosses": lua.table_from({"Deku Tree": "Water Temple",
                                                         "Water Temple": "Deku Tree"}),
                               "apootrr": lua.table_from({"fixed": lua.table_from(fixed)})})
        handlers["clear"](slot)
        stage = lambda name: objects[pt.SETTING_PREFIX + name].CurrentStage
        values = {s[1]: list(s[3].values()) for s in lua.globals().SETTING_ITEMS.values() if s[3]}
        self.assertEqual(values["ganon_boss_key"][stage("ganon_boss_key")], "stones")
        self.assertNotIn("small_keys", values)  # fixed in the tracker (FIXED_SETTINGS)
        self.assertEqual(values["shuffle_shops"][stage("shuffle_shops")], "4")
        self.assertEqual(objects[pt.SETTING_PREFIX + "bridge_count"].AcquiredCount, 4)
        self.assertTrue(objects[pt.SETTING_PREFIX + "shuffle_dungeon_entrances"].Active)
        self.assertTrue(objects[pt.SETTING_PREFIX + pt.TRICK_PREFIX + "botw_lensless"].Active)
        self.assertFalse(objects[pt.SETTING_PREFIX + pt.TRICK_PREFIX + "lensless_wasteland"].Active)
        deku = pt.SETTING_PREFIX + pt.entrance_setting("Deku Tree")
        self.assertEqual(values[pt.entrance_setting("Deku Tree")][objects[deku].CurrentStage], "Jabu Jabus Belly")
        door = pt.boss_setting("Deku Tree")
        self.assertEqual(values[door][stage(door)], "Water Temple")
        received = ["Progressive Hookshot", "Progressive Hookshot", "Progressive Hookshot", "Progressive Bomb Bag",
                    "Progressive Bomb Bag", "Piece of Heart", "Piece of Heart", "Small Key (Forest Temple)",
                    "Fire Arrows", "Green Rupee"]
        for i, name in enumerate(received):
            handlers["item"](i, table.item_ids[name], name, 1)
        handlers["item"](0, table.item_ids["Fire Arrows"], "Fire Arrows", 1)  # sent again: ignored
        self.assertEqual(objects["Progressive_Hookshot"].CurrentStage, 2)  # capped at the Longshot
        self.assertEqual(objects["Bomb_Bag"].CurrentStage, 2)  # highest level
        self.assertEqual(objects["Heart_Piece"].AcquiredCount, 2)
        self.assertEqual(objects["Small_Key_Forest_Temple"].AcquiredCount, 1)
        self.assertTrue(objects["Fire_Arrows"].Active)
        name = "Deku Tree Slingshot Chest"
        handlers["location"](table.location_ids[name], name)
        pin = next(loc["name"] for loc in json.loads(files["locations/locations.json"])
                   for s in loc["sections"] if s["name"] == name)
        self.assertEqual(objects[f"@{pin}/{name}"].AvailableChestCount, 0)
        # boss rewards: Link's Pocket at the start (shuffle_rewards is vanilla, skip_cutscenes none: not here)
        self.assertFalse(objects["Light_Medallion"].Active)
        self.assertEqual(asked, [("notify", ["ootrr_rewards_0_3"]), ("get", ["ootrr_rewards_0_3"])])
        locs = json.loads(files["locations/locations.json"])
        section = {s["name"]: f"@{loc['name']}/{s['name']}" for loc in locs for s in loc["sections"]}
        heart = "Deku Tree Queen Gohma Heart"  # the boss is beaten: its reward
        handlers["location"](table.location_ids[heart], heart)
        self.assertTrue(objects["Water_Medallion"].Active)
        self.assertEqual(objects[section["Queen Gohma"]].AvailableChestCount, 0)
        self.assertFalse(objects["Kokiri_Emerald"].Active)
        handlers["retrieved"]("ootrr_rewards_0_3", lua.table_from({"Item_Stone_Forest": True}))  # the game's flags
        self.assertTrue(objects["Kokiri_Emerald"].Active)
        self.assertEqual(objects[section["Morpha"]].AvailableChestCount, 0)
        handlers["setreply"]("ootrr_rewards_9_9", lua.table_from({"Item_Medal_Spirit": True}), None)  # not ours
        self.assertFalse(objects["Spirit_Medallion"].Active)
        handlers["clear"](slot)  # a new connection: everything again from the server
        self.assertEqual(objects[f"@{pin}/{name}"].AvailableChestCount, 1)
        self.assertEqual(objects["Progressive_Hookshot"].CurrentStage, 0)
        self.assertFalse(objects["Water_Medallion"].Active)
        settings["shuffle_rewards"] = "shuffled"  # Link's Pocket: a start location
        handlers["clear"](lua.table_from({"settings": lua.table_from(settings),
                                          "apootrr": lua.table_from({"fixed": lua.table_from(fixed)})}))
        self.assertTrue(objects["Light_Medallion"].Active)
        self.assertEqual(objects[section["Links Pocket"]].AvailableChestCount, 0)
        # Song from Impa and Zelda's Letter: start locations with open_door_of_time (the intro gives them)
        self.assertFalse(objects["Bolero_of_Fire"].Active)
        self.assertFalse(objects["Zeldas_Lullaby"].Active)
        settings["open_door_of_time"] = True
        handlers["clear"](lua.table_from({"settings": lua.table_from(settings),
                                          "apootrr": lua.table_from({"fixed": lua.table_from(fixed)})}))
        self.assertTrue(objects["Bolero_of_Fire"].Active)  # the song the seed put at Impa, not the vanilla one
        self.assertFalse(objects["Zeldas_Lullaby"].Active)
        self.assertTrue(objects["Zeldas_Letter"].Active)
        self.assertEqual(objects[section["Song from Impa"]].AvailableChestCount, 0)
        # skip_cutscenes "safe", as the Archipelago world always plays: Link's Pocket is a start location again
        settings["shuffle_rewards"] = "vanilla"
        settings["skip_cutscenes"] = "safe"
        handlers["clear"](lua.table_from({"settings": lua.table_from(settings),
                                          "apootrr": lua.table_from({"fixed": lua.table_from(fixed)})}))
        self.assertTrue(objects["Light_Medallion"].Active)


if __name__ == "__main__":
    unittest.main()
