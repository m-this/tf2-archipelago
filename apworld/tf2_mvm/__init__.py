"""Team Fortress 2 Mann vs Machine.

The item and location tables come from ``gamedata/`` in Go and are read out of
``data/`` by :mod:`.data`; see ADR 0001. What lives here is the part that is not
data: which missions a seed draws, how they gate each other, what the goal is,
and what the server needs to know afterwards.
"""

import logging
import math
from collections.abc import Callable
from typing import ClassVar

from BaseClasses import CollectionState, Item, ItemClassification, Location, Region, Tutorial
from Options import OptionError
from worlds.AutoWorld import WebWorld, World

from . import data
from .options import RANDOM, TF2MvMOptions, option_groups
from .rules import REQUIREMENTS, Requirement

CLASSIFICATIONS = {
    "progression": ItemClassification.progression,
    "useful": ItemClassification.useful,
    "filler": ItemClassification.filler,
    "trap": ItemClassification.trap,
}

# The class_weapon_slots value that hands the slots out by name instead of in
# the class's own order. Not spelled "random", which Archipelago keeps for
# "roll this option for me" on every option there is.
ANY_ORDER = 2

BUFF_REQUIREMENTS = {
    "normal": 1,
    "intermediate": 2,
    "advanced": 3,
    "expert": 4,
    "haunted": 5,
}

IMPORTANCE_OPTION_BY_KIND = {
    "mission_ticket": "mission_ticket_importance",
    "class": "class_unlock_importance",
    "weapon_slot": "weapon_slot_importance",
    "class_weapon_slot": "weapon_slot_importance",
    "weapon_buff": "weapon_buff_importance",
}

MISSION_MODIFIERS = (
    {
        "key": "low_gravity",
        "name": "Low Gravity",
        "kind": "environment",
        "description": "World gravity is halved, giving everyone much more airtime.",
        "exclusive_group": "gravity",
    },
    {
        "key": "high_gravity",
        "name": "High Gravity",
        "kind": "environment",
        "description": "Gravity is increased by 50%, making airtime hard-earned.",
        "exclusive_group": "gravity",
    },
    {
        "key": "blast_plating",
        "name": "Blast Plating",
        "kind": "robots",
        "description": "Enemy robots have 50% blast resistance.",
        "exclusive_group": "",
    },
    {
        "key": "thermal_shielding",
        "name": "Thermal Shielding",
        "kind": "robots",
        "description": "Enemy robots have 50% fire resistance.",
        "exclusive_group": "",
    },
    {
        "key": "ballistic_plating",
        "name": "Ballistic Plating",
        "kind": "robots",
        "description": "Enemy robots have 50% bullet resistance.",
        "exclusive_group": "",
    },
    {
        "key": "fragile_mercenaries",
        "name": "Fragile Mercenaries",
        "kind": "players",
        "description": "Human defenders take 25% more damage.",
        "exclusive_group": "",
    },
    {
        "key": "overclocked_servos",
        "name": "Overclocked Servos",
        "kind": "robots",
        "description": "Enemy robots move 15% faster.",
        "exclusive_group": "",
    },
    {
        "key": "loaded_dice",
        "name": "Loaded Dice",
        "kind": "robots",
        "description": "Every enemy robot weapon can randomly crit, with a 33% base chance.",
        "exclusive_group": "",
    },
    {
        "key": "weaponized_tanks",
        "name": "Weaponized Tanks",
        "kind": "robots",
        "description": (
            "Each tank carries an invulnerable level 2 sentry until the tank is destroyed."
        ),
        "exclusive_group": "",
    },
    {
        "key": "miniature_menace",
        "name": "Miniature Menace",
        "kind": "robots",
        "description": "Robots and tanks are 50% size with 33% less health and 25% more speed.",
        "exclusive_group": "",
    },
    {
        "key": "bot_surge",
        "name": "Bot Surge",
        "kind": "waves",
        "description": (
            "Robot groups immediately refill open enemy slots, keeping the wave under "
            "constant pressure."
        ),
        "exclusive_group": "",
    },
    {
        "key": "faulty_calibration",
        "name": "Faulty Calibration",
        "kind": "players",
        "description": (
            "Player weapons suffer severe bullet and flame spread, while projectiles "
            "and precision shots deviate from the crosshair."
        ),
        "exclusive_group": "",
    },
    {
        "key": "loose_footing",
        "name": "Loose Footing",
        "kind": "environment",
        "description": (
            "Ground friction and acceleration are heavily reduced, giving everyone icy "
            "momentum, while all knockback is tripled."
        ),
        "exclusive_group": "",
    },
    {
        "key": "mental",
        "name": "Mental",
        "kind": "robots",
        "description": (
            "Enemies stay cloaked. Normal hits briefly reveal a shimmer; "
            "reveal-on-hit buffs decloak for five seconds."
        ),
        "exclusive_group": "",
    },
    {
        "key": "make_it_count",
        "name": "Make it Count",
        "kind": "players",
        "description": (
            "RED non-melee weapons and sentries deal 2.5x damage. RED reserve ammo and "
            "Engineer metal capacity are reduced by 75%; dispensers supply ammo and metal "
            "every four seconds."
        ),
        "exclusive_group": "",
    },
)


class TF2MvMItem(Item):
    game = data.GAME


class TF2MvMLocation(Location):
    game = data.GAME


class TF2MvMWeb(WebWorld):
    theme = "dirt"
    option_groups = option_groups
    game_info_languages: ClassVar[list[str]] = ["en", "fr"]
    tutorials: ClassVar[list[Tutorial]] = [
        Tutorial(
            "Multiworld Setup Guide",
            "A guide to running a Team Fortress 2 Mann vs Machine server for Archipelago.",
            "English",
            "setup_en.md",
            "setup/en",
            ["mathis"],
        ),
        Tutorial(
            "Multiworld Setup Guide",
            "Un guide pour héberger un serveur Team Fortress 2 Mann vs Machine pour Archipelago.",
            "Français",
            "setup_fr.md",
            "setup/fr",
            ["mathis"],
        ),
    ]


class TF2MvMWorld(World):
    """Mann vs Machine is the co-operative mode of Team Fortress 2. A run draws
    a set of missions. Each wave that the team clears is a check. The mission
    tickets, the mercenary classes and the loadout slots are the items. The
    whole server plays one slot, so all the players share the unlocks and
    nobody installs a modification.
    """

    game = data.GAME
    options_dataclass = TF2MvMOptions
    options: TF2MvMOptions
    web = TF2MvMWeb()
    topology_present = True

    item_name_to_id = data.ITEM_NAME_TO_ID
    location_name_to_id = data.LOCATION_NAME_TO_ID
    item_name_groups = data.ITEM_NAME_GROUPS

    missions: list[data.Mission]
    start_mission: data.Mission
    goal_mission: data.Mission
    start_items: list[str]
    bot_card_rewards: list[str]
    missionsanity_target: int
    mission_modifiers: dict[str, list[dict[str, str]]]

    def generate_early(self) -> None:
        available = self._available_missions()
        if not available:
            raise OptionError(
                f"{self.player_name}: excluded_missions leaves nothing in a "
                f"{self.options.difficulty_pool.current_key} pool."
            )
        asked = self._asked_start_mission(available)
        wanted = min(self.options.mission_count.value, len(available))
        if wanted < self.options.mission_count.value:
            logging.warning(
                "%s: asked for %d missions and the pool holds %d, so the run uses %d. "
                "Turn more missions on, name the mods they need in server_mods, "
                "or lower difficulty_pool.",
                self.player_name,
                self.options.mission_count.value,
                len(available),
                wanted,
            )
        drawn = self._draw(available, wanted, asked)
        spare = [mission for mission in available if mission not in drawn]

        # Widening closes a shortfall: a mission adds more waves as checks than the ticket it costs.
        while self._shortfall(drawn, asked) > 0 and spare:
            drawn.append(spare.pop(self.random.randrange(len(spare))))
        if self._shortfall(drawn, asked) > 0:
            raise OptionError(
                f"{self.player_name}: a {self.options.difficulty_pool.current_key} pool holds "
                f"{len(available)} mission(s), too few checks for the unlocks the run needs. "
                f"Lower difficulty_pool."
            )
        self._open_the_run(drawn, spare, asked)
        if len(drawn) > wanted:
            logging.info(
                "%s: drew %d missions rather than %d, so the run has room for its unlocks",
                self.player_name,
                len(drawn),
                wanted,
            )

        self.missions = sorted(drawn, key=self._tier_order)
        self.start_mission = asked or self.missions[0]
        self.goal_mission = self.missions[-1]
        self.mission_modifiers = self._draw_mission_modifiers()
        # Clearing the start mission would win on the spot, which is not a run.
        if (
            self.options.goal.current_key == "final_boss"
            and self.goal_mission is self.start_mission
            and len(self.missions) > 1
        ):
            raise OptionError(
                f"{self.player_name}: start_mission is {self.start_mission.name!r}, the hardest "
                f"mission of the run, and the Final Boss goal is that mission. Name an easier "
                f"start_mission, or set goal to missionsanity."
            )

        self.missionsanity_target = self._missionsanity_count(len(self.missions))

        requirement = REQUIREMENTS[self.start_mission.difficulty]
        tickets = (
            [data.TICKET_NAMES[mission.id] for mission in self.missions]
            if self.options.mission_ticket_importance.current_key == "disabled"
            else [data.TICKET_NAMES[self.start_mission.id]]
        )
        classes = (
            list(data.CLASS_NAMES)
            if self.options.class_unlock_importance.current_key == "disabled"
            else self._start_classes(requirement.classes)
        )
        if self.options.weapon_slot_importance.current_key == "disabled":
            if self.options.class_weapon_slots.value == ANY_ORDER:
                slots = [name for names in data.CLASS_NAMED_SLOT_ITEMS.values() for name in names]
            elif self.options.class_weapon_slots.value:
                slots = [
                    name
                    for name in data.CLASS_SLOT_ITEMS.values()
                    for _ in range(data.CLASS_SLOT_COUNT)
                ]
            else:
                slots = [data.PROGRESSIVE_WEAPON_SLOT] * data.WEAPON_SLOT_COUNT
        elif self.options.class_weapon_slots.value == ANY_ORDER:
            # Named slots are still handed out in the class's own order to
            # start with: the tier says how many, and the first of a class's
            # order is the one it is played with.
            slots = [
                name
                for class_item in classes
                for name in data.CLASS_NAMED_SLOT_ITEMS[class_item][: requirement.slots - 1]
            ]
        elif self.options.class_weapon_slots.value:
            # Each starting class holds its free first slot and earns the rest
            # of what the tier asks for.
            slots = [
                data.CLASS_SLOT_ITEMS[name]
                for name in classes
                for _ in range(requirement.slots - 1)
            ]
        else:
            slots = [data.PROGRESSIVE_WEAPON_SLOT] * requirement.slots
        self.start_items = [*tickets, *classes, *slots]
        self.bot_card_rewards = []
        if self.options.bot_cards.value:
            if self.options.starting_bot_card_mode.current_key == "stock_classes":
                starters = list(data.STOCK_BOT_CARD_BASES)
            else:
                starters = self.random.sample(
                    data.BOT_CARD_BASES, self.options.starting_bot_cards.value
                )
            self.start_items.extend(self._roll_bot_card(base) for base in starters)
            remaining = [base for base in data.BOT_CARD_BASES if base not in starters]
            self.random.shuffle(remaining)
            self.bot_card_rewards = [self._roll_bot_card(base) for base in remaining]

    def _open_the_run(
        self, drawn: list[data.Mission], spare: list[data.Mission], asked: data.Mission | None
    ) -> None:
        """Change the draw, in place, when no placement can take it past its first missions.

        Swapping one mission keeps mission_count, so that is tried first: for a
        mission of the same tier, then for any. Adding missions comes after. A
        draw that already works is left alone and rolls nothing.
        """
        if not self._locked_out(drawn, asked):
            return
        by_tier = sorted(drawn, key=self._tier_order)
        hardest = by_tier[-1]
        for same_tier in (True, False):
            for out in by_tier:
                if out is asked:
                    continue
                kept = [mission for mission in drawn if mission is not out]
                fits = [
                    mission
                    for mission in spare
                    if (mission.difficulty == out.difficulty or not same_tier)
                    # The hardest mission is the goal of a Final Boss run.
                    and (out is hardest or self._tier_order(mission) < self._tier_order(hardest))
                    and self._opens([*kept, mission], asked)
                ]
                if fits:
                    chosen = self.random.choice(fits)
                    drawn[:] = [*kept, chosen]
                    logging.info(
                        "%s: drew %s in place of %s, which left too few checks "
                        "to unlock the rest of the run",
                        self.player_name,
                        chosen.name,
                        out.name,
                    )
                    return
        while spare:
            fits = [mission for mission in spare if self._opens([*drawn, mission], asked)]
            chosen = self.random.choice(fits or spare)
            spare.remove(chosen)
            drawn.append(chosen)
            if fits:
                return
        raise OptionError(
            f"{self.player_name}: the first missions of the run hold too few checks to unlock "
            f"the next one, and no other draw from the pool does better. "
            f"{self._ways_to_open_the_run(asked)}"
        )

    def _opens(self, missions: list[data.Mission], asked: data.Mission | None) -> bool:
        if (
            asked is not None
            and self.options.goal.current_key == "final_boss"
            and max(missions, key=self._tier_order) is asked
        ):
            return False
        return self._shortfall(missions, asked) <= 0 and not self._locked_out(missions, asked)

    def _ways_to_open_the_run(self, asked: data.Mission | None) -> str:
        """The options that would help, leaving out the ones already set that way."""
        options = self.options
        ways = [
            (not options.victory_caches.value, "turn victory_caches on"),
            (not options.milestone_checks.value, "turn milestone_checks on"),
            (bool(options.medal_on_clear.value), "turn medal_on_clear off"),
            (
                options.weapon_buff_importance.current_key == "progression",
                "set weapon_buff_importance to useful",
            ),
            (bool(options.class_weapon_slots.value), "turn class_weapon_slots off"),
            (asked is not None, "name another start_mission"),
            (bool(options.excluded_missions.value), "take missions out of excluded_missions"),
            (bool(options.exclude_locations.value), "take checks out of exclude_locations"),
        ]
        return f"Try one of these: {', '.join(way for helps, way in ways if helps)}."

    def _locked_out(
        self, missions: list[data.Mission], start: data.Mission | None
    ) -> list[data.Mission]:
        """The missions no placement can open, counting the best case.

        A mission opens once the checks already in reach can hold every unlock
        it asks for on top of the ones spent so far. Opening one always gives
        back at least the check its ticket took, so the order they open in does
        not matter. In a multiworld the other games hold unlocks too, and what
        this world offers alone says nothing.
        """
        if self.multiworld.players > 1:
            return []
        if start is None:
            start = min(missions, key=self._tier_order)
        ticketed = self.options.mission_ticket_importance.current_key == "progression"
        milestones = [
            self._milestone_tickets(milestone.name, len(missions))
            for milestone in data.MILESTONES
            if self.options.milestone_checks.value
            and milestone.name not in self.options.exclude_locations.value
        ]
        room = self._start_inventory_count("mission_ticket") + self._free_checks(start)
        opened = [start]
        locked = sorted((m for m in missions if m is not start), key=self._tier_order)
        spent = 0

        def next_open() -> data.Mission | None:
            # Tickets to missions still locked are worth holding: they open milestones.
            for held in range(len(opened), len(missions) + 1):
                checks = room + sum(tickets <= held for tickets in milestones)
                for mission in locked:
                    tickets = max(held, len(opened) + 1) - 1 if ticketed else 0
                    owed = max(spent, self._unlocks_owed(start, mission))
                    if tickets + owed <= checks:
                        return mission
                if held + spent > checks:
                    return None
            return None

        while locked and (mission := next_open()):
            locked.remove(mission)
            opened.append(mission)
            spent = max(spent, self._unlocks_owed(start, mission))
            room += self._free_checks(mission)
        if locked and self.options.accessibility.current_key == "minimal":
            if self.options.goal.current_key == "missionsanity":
                won = len(opened) >= self._missionsanity_count(len(missions))
            else:
                won = max(missions, key=self._tier_order) in opened
            return [] if won else locked
        return locked

    def _unlocks_owed(self, start: data.Mission, mission: data.Mission) -> int:
        """Classes, slots and buffs a mission asks for beyond the starting loadout.

        What start_inventory adds counts in full, even where it repeats a class
        the run already starts with: a draw is only changed when it has to be.
        """
        held = REQUIREMENTS[start.difficulty]
        wanted = REQUIREMENTS[mission.difficulty]
        classes_gate = self.options.class_unlock_importance.current_key == "progression"
        slots_gate = self.options.weapon_slot_importance.current_key == "progression"
        more_slots = max(0, wanted.slots - held.slots) if slots_gate else 0
        if self.options.class_weapon_slots.value:
            # The slots given at the start belong to the classes given at the start.
            all_classes = self.options.class_unlock_importance.current_key == "disabled"
            ready = min(wanted.classes, len(data.CLASS_NAMES) if all_classes else held.classes)
            per_new_class = int(classes_gate) + (wanted.slots - 1 if slots_gate else 0)
            owed = ready * more_slots + (wanted.classes - ready) * per_new_class
            owed = max(0, owed - self._start_inventory_count("class", "class_weapon_slot"))
        else:
            owed = max(0, more_slots - self._start_inventory_count("weapon_slot"))
            if classes_gate:
                more_classes = wanted.classes - held.classes
                owed += max(0, more_classes - self._start_inventory_count("class"))
        if self.options.weapon_buff_importance.current_key == "progression":
            buffs = BUFF_REQUIREMENTS[mission.difficulty]
            owed += max(0, buffs - self._start_inventory_count("weapon_buff"))
        return owed

    def _free_checks(self, mission: data.Mission) -> int:
        """Checks of a mission that can hold an unlock."""
        closed = set(self.options.exclude_locations.value)
        if self.options.medal_on_clear.value:
            closed.add(f"{mission.name} Complete")
        return sum(location.name not in closed for location in self._checks(mission))

    def _start_inventory_count(self, *kinds: str) -> int:
        return sum(
            count
            for name, count in self.options.start_inventory.value.items()
            if data.ITEMS_BY_NAME[name].kind in kinds
        )

    def _missionsanity_count(self, mission_count: int) -> int:
        share = self.options.missionsanity_percentage.value / 100
        return max(1, math.ceil(mission_count * share))

    def _roll_bot_card(self, base: str) -> str:
        # Two independent draws: a Giant is not intrinsically Legendary.
        tier = self.random.choices(("Common", "Elite", "Legendary"), (50, 40, 10))[0]
        form = self.random.choices(("Human", "Robot", "Giant"), (50, 40, 10))[0]
        return data.BOT_CARD_VARIANTS[(base, tier, form)]

    def _asked_start_mission(self, available: list[data.Mission]) -> data.Mission | None:
        """The mission start_mission names, or None for the easiest one drawn."""
        wanted = self.options.start_mission.value
        if wanted == RANDOM:
            return None
        for mission in available:
            if mission.name == wanted:
                return mission
        raise OptionError(
            f"{self.player_name}: start_mission is {wanted!r}, which a "
            f"{self.options.difficulty_pool.current_key} pool does not hold, or "
            f"excluded_missions keeps out."
        )

    def _draw_mission_modifiers(self) -> dict[str, list[dict[str, str]]]:
        if not self.options.mission_modifiers.value:
            return {}
        minimum = self.options.minimum_mission_modifiers.value
        maximum = self.options.maximum_mission_modifiers.value
        if minimum > maximum:
            raise OptionError(
                f"{self.player_name}: minimum_mission_modifiers ({minimum}) is greater than "
                f"maximum_mission_modifiers ({maximum})."
            )

        assignments: dict[str, list[dict[str, str]]] = {}
        for mission in self.missions:
            wanted = self.random.randint(minimum, maximum)
            candidates = list(MISSION_MODIFIERS)
            self.random.shuffle(candidates)
            picked: list[dict[str, str]] = []
            groups: set[str] = set()
            for modifier in candidates:
                # Before the append, or a draw of zero never matches and the
                # mission gets every modifier the exclusive groups allow.
                if len(picked) == wanted:
                    break
                group = modifier["exclusive_group"]
                if group and group in groups:
                    continue
                picked.append(
                    {
                        "key": modifier["key"],
                        "name": modifier["name"],
                        "kind": modifier["kind"],
                        "description": modifier["description"],
                    }
                )
                if group:
                    groups.add(group)
            assignments[mission.pop_file] = picked
        return assignments

    def _draw(
        self, available: list[data.Mission], wanted: int, asked: data.Mission | None
    ) -> list[data.Mission]:
        if asked is None:
            return self.random.sample(available, wanted)
        rest = [mission for mission in available if mission is not asked]
        return [asked, *self.random.sample(rest, wanted - 1)]

    def _start_classes(self, count: int) -> list[str]:
        """The classes the run starts with, one of them named by start_class."""
        wanted = self.options.start_class.value
        if wanted == RANDOM:
            return self.random.sample(data.CLASS_NAMES, count)
        first = data.CLASS_ITEM_BY_MERC[wanted]
        rest = [name for name in data.CLASS_NAMES if name != first]
        return [first, *self.random.sample(rest, count - 1)]

    def create_regions(self) -> None:
        menu = Region(self.origin_region_name, self.player, self.multiworld)
        self.multiworld.regions.append(menu)
        for mission in self.missions:
            region = Region(mission.name, self.player, self.multiworld)
            region.add_locations(
                {location.name: location.id for location in self._checks(mission)}, TF2MvMLocation
            )
            self.multiworld.regions.append(region)
            menu.connect(region, f"Deploy to {mission.name}", self._deploy_rule(mission))
        # Any open mission progresses a milestone, and the start mission is
        # always open, so the region needs no rule of its own. The milestones
        # themselves do: see _milestone_rule.
        if self.options.milestone_checks.value:
            grind = Region("Milestones", self.player, self.multiworld)
            grind.add_locations(
                {milestone.name: milestone.id for milestone in data.MILESTONES}, TF2MvMLocation
            )
            self.multiworld.regions.append(grind)
            menu.connect(grind, "Grind")
            for location in grind.locations:
                rule = self._milestone_rule(location.name)
                if rule is not None:
                    location.access_rule = rule

    def create_items(self) -> None:
        for name in self.start_items:
            self.push_precollected(self.create_item(name))

        self._lock_medals()

        pool = [
            self.create_item(data.TICKET_NAMES[mission.id])
            for mission in self.missions
            if mission is not self.start_mission
            and self.options.mission_ticket_importance.current_key != "disabled"
        ]
        pool += [
            self.create_item(name) for name in data.CLASS_NAMES if name not in self.start_items
        ]
        if self.options.class_weapon_slots.value == ANY_ORDER:
            for names in data.CLASS_NAMED_SLOT_ITEMS.values():
                pool += [self.create_item(name) for name in names if name not in self.start_items]
        elif self.options.class_weapon_slots.value:
            for slot_item in data.CLASS_SLOT_ITEMS.values():
                held = self.start_items.count(slot_item)
                pool += [self.create_item(slot_item) for _ in range(data.CLASS_SLOT_COUNT - held)]
        else:
            slots_held = self.start_items.count(data.PROGRESSIVE_WEAPON_SLOT)
            pool += [
                self.create_item(data.PROGRESSIVE_WEAPON_SLOT)
                for _ in range(data.WEAPON_SLOT_COUNT - slots_held)
            ]

        # A server setting is one copy and takes one check, like a trap: the
        # run gains a lever and loses a reward, which is the trade for it.
        if self.options.server_settings.value:
            pool += [self.create_item(name) for name in data.SERVER_SETTING_NAMES]

        # Traps, buffs and cash share the non-progression space. A trap takes a
        # check from a reward rather than adding one. Rounded up, so any share
        # above zero puts at least one trap in a run too small for a whole
        # percent; zero stays zero.
        open_slots = self._free_check_count(self.missions) - len(pool)
        if self.options.bot_cards.value:
            card_count = min(max(0, open_slots), len(self.bot_card_rewards))
            pool += [self.create_item(name) for name in self.bot_card_rewards[:card_count]]
            open_slots -= card_count
        trap_count = min(
            open_slots, math.ceil(open_slots * self.options.trap_percentage.value / 100)
        )
        trap_names = self._trap_names()
        pool += [self.create_item(self.random.choice(trap_names)) for _ in range(trap_count)]
        open_slots -= trap_count

        # Numeric buff permutations may repeat as levels; toggles remain unique.
        buff_count = (
            0 if self.options.weapon_buff_importance.current_key == "disabled" else open_slots
        )
        if self.options.cash_rewards.value and buff_count:
            buff_count = math.ceil(open_slots * self.options.weapon_buff_percentage.value / 100)
        if self.options.weapon_buff_importance.current_key == "progression":
            buff_count = max(buff_count, max(BUFF_REQUIREMENTS.values()))
        pool += [self.create_item(name) for name in self._draw_weapon_buffs(buff_count)]
        pool += [
            self.create_filler() for _ in range(self._free_check_count(self.missions) - len(pool))
        ]
        self.multiworld.itempool += pool

    def _lock_medals(self) -> None:
        """Put each mission's medal on its own clear, out of the multiworld."""
        if not self.options.medal_on_clear.value:
            return
        for mission in self.missions:
            location = self.get_location(f"{mission.name} Complete")
            location.place_locked_item(self.create_item(data.MEDAL_NAMES[mission.id]))

    def _free_check_count(self, missions: list[data.Mission]) -> int:
        """Checks the pool may fill, which is every check less the locked ones.

        A locked medal holds its clear, so filling that many more items than
        there are free locations is a generation failure rather than a full
        pool.
        """
        checks = self._check_count(missions)
        if self.options.medal_on_clear.value:
            checks -= len(missions)
        return checks

    def _draw_weapon_buffs(self, count: int) -> list[str]:
        """Draw reward names, repeating numeric buffs but never toggles."""
        unused = list(data.WEAPON_BUFF_NAMES)
        stackable_drawn: list[str] = []
        drawn: list[str] = []
        stack_chance = self.options.weapon_buff_stack_chance.value
        while len(drawn) < count and (unused or stackable_drawn):
            stack = bool(stackable_drawn) and self.random.randrange(100) < stack_chance
            if stack or not unused:
                drawn.append(self.random.choice(stackable_drawn))
                continue
            name = unused.pop(self.random.randrange(len(unused)))
            drawn.append(name)
            if name in data.STACKABLE_WEAPON_BUFF_NAMES:
                stackable_drawn.append(name)
        return drawn

    def fill_hook(self, progitempool: list[Item], *_other_pools: object) -> None:
        """Have the ticket to the easiest locked mission placed last.

        The fill takes items from the end of the list, and the start mission
        has only a handful of checks. When the ticket that opens the next
        mission comes up after those checks went to later unlocks, no swap gets
        it back in and generation dies with a FillError. Held to the end, the
        fill assumes it for every other unlock, so they can go past the start
        mission instead of crowding it.
        """
        for mission in self.missions:
            name = data.TICKET_NAMES[mission.id]
            for index, item in enumerate(progitempool):
                if item.player == self.player and item.name == name:
                    progitempool.insert(0, progitempool.pop(index))
                    return

    def set_rules(self) -> None:
        if self.options.goal.current_key == "missionsanity":
            self.multiworld.completion_condition[self.player] = self._missionsanity_rule()
        else:
            self.multiworld.completion_condition[self.player] = self._final_boss_rule()

    def create_item(self, name: str) -> TF2MvMItem:
        item = data.ITEMS_BY_NAME[name]
        classification = item.classification
        if option_name := IMPORTANCE_OPTION_BY_KIND.get(item.kind):
            mode = getattr(self.options, option_name).current_key
            # Archipelago only collects advancement items into logic state.
            # Disabled unlocks are all precollected, never placed in the pool.
            classification = "progression" if mode == "disabled" else mode
        return TF2MvMItem(name, CLASSIFICATIONS[classification], item.id, self.player)

    def get_filler_item_name(self) -> str:
        return self.random.choice(data.FILLER_NAMES)

    def fill_slot_data(self) -> dict[str, object]:
        # What the bridge cannot work out from gamedata alone, plus the small
        # piece of generated state the public tracker API otherwise omits.
        # Use MultiWorld's final list rather than self.start_items: common
        # start-inventory options can add precollected items of their own.
        return {
            "format_version": data.FORMAT_VERSION,
            "missions": [mission.pop_file for mission in self.missions],
            "goal": self.options.goal.current_key,
            "start_mission": self.start_mission.pop_file,
            "goal_mission": self.goal_mission.pop_file,
            "missionsanity_target": self.missionsanity_target,
            "death_link": bool(self.options.death_link.value),
            "server_mods": sorted(self.options.server_mods.value),
            "mission_ticket_importance": self.options.mission_ticket_importance.current_key,
            "mission_modifiers": self.mission_modifiers,
            "victory_caches": bool(self.options.victory_caches.value),
            "milestone_checks": bool(self.options.milestone_checks.value),
            "class_weapon_slots": bool(self.options.class_weapon_slots.value),
            "class_weapon_slots_any_order": self.options.class_weapon_slots.value == ANY_ORDER,
            "giantsanity": bool(self.options.giantsanity.value),
            "tanksanity": bool(self.options.tanksanity.value),
            "tracker": {
                "version": 1,
                "starting_items": [
                    item.name for item in self.multiworld.precollected_items[self.player]
                ],
            },
        }

    def _trap_names(self) -> tuple[str, ...]:
        # A one-name tuple draws the way the Jarate-only seeds did, so a player
        # file without traps regenerates the same seed it always did.
        chosen = self.options.traps.value or {data.TRAP_KEY_DEFAULT}
        return tuple(name for key, name in data.TRAP_NAMES_BY_KEY.items() if key in chosen)

    def _available_missions(self) -> list[data.Mission]:
        floor = data.DIFFICULTIES.index(self.options.difficulty_pool.current_key)
        allowed = data.DIFFICULTIES[floor:]
        excluded = self.options.excluded_missions.value
        mods = self.options.server_mods.value
        community = bool(self.options.community_missions.value)
        return [
            mission
            for mission in data.MISSIONS
            if mission.seedable_with(mods)
            and mission.difficulty in allowed
            and mission.name not in excluded
            and (community or not mission.community)
        ]

    @staticmethod
    def _tier_order(mission: data.Mission) -> tuple[int, int]:
        return data.DIFFICULTIES.index(mission.difficulty), mission.id

    def _checks(self, mission: data.Mission) -> tuple[data.Location, ...]:
        return mission.checks(
            bool(self.options.victory_caches.value),
            bool(self.options.giantsanity.value),
            bool(self.options.tanksanity.value),
        )

    def _check_count(self, missions: list[data.Mission]) -> int:
        # The export decides how many checks a mission holds. Counting the
        # waves and adding one for the clear stopped being that the day a
        # mission grew a tank check. The caches and per-kill checks are the
        # options' to add, and the milestones belong to the run rather than to
        # a mission.
        checks = sum(len(self._checks(mission)) for mission in missions)
        if self.options.milestone_checks.value:
            checks += len(data.MILESTONES)
        return checks

    def _shortfall(self, missions: list[data.Mission], start: data.Mission | None) -> int:
        """Unlock items owed minus the checks there is room for; filler only closes a surplus."""
        if start is None:
            start = min(missions, key=self._tier_order)
        requirement = REQUIREMENTS[start.difficulty]
        if self.options.weapon_slot_importance.current_key == "disabled":
            slot_unlocks = 0
        elif self.options.class_weapon_slots.value:
            slot_unlocks = len(data.CLASS_SLOT_ITEMS) * data.CLASS_SLOT_COUNT - (
                len(data.CLASS_NAMES)
                if self.options.class_unlock_importance.current_key == "disabled"
                else requirement.classes
            ) * (requirement.slots - 1)
        else:
            slot_unlocks = data.WEAPON_SLOT_COUNT - requirement.slots
        ticket_unlocks = (
            0
            if self.options.mission_ticket_importance.current_key == "disabled"
            else len(missions) - 1
        )
        class_unlocks = (
            0
            if self.options.class_unlock_importance.current_key == "disabled"
            else len(data.CLASS_NAMES) - requirement.classes
        )
        unlocks = ticket_unlocks + class_unlocks + slot_unlocks
        if self.options.weapon_buff_importance.current_key == "progression":
            unlocks += max(BUFF_REQUIREMENTS.values())
        return unlocks - self._free_check_count(missions)

    def _milestone_rule(self, name: str) -> Callable[[CollectionState], bool] | None:
        wanted = self._milestone_tickets(name, len(self.missions))
        if wanted <= 0:
            return None
        player = self.player

        def reached(state: CollectionState) -> bool:
            return state.has_group("Mission Tickets", player, wanted)

        return reached

    def _milestone_tickets(self, name: str, mission_count: int) -> int:
        """How many missions a tally has to wait for, zero when it is open from the start.

        Every milestone used to sit in sphere 0, so a progression item could be
        placed behind "40 Tanks Destroyed" on the first move. Roseburst reported
        what that costs: a multiworld held up while one player replayed Village
        Vanguard ten times, because the only tanks they could reach were there.

        The tally is still reachable the moment the run starts, so this is not
        about possibility, it is about depth. The k-th tally of its kind waits
        for its share of the run's mission tickets, so the long ones sit behind
        most of the run and nothing early can hide behind them.

        Tickets that are not progression cannot gate anything, and that setting
        already asks for a shallower run, so it keeps the old behaviour.
        """
        if self.options.mission_ticket_importance.current_key != "progression":
            return 0
        kind = next((one.kind for one in data.MILESTONES if one.name == name), None)
        if kind is None:
            return 0
        ranked = sorted(
            (one for one in data.MILESTONES if one.kind == kind), key=lambda one: one.threshold
        )
        rank = next(index for index, one in enumerate(ranked) if one.name == name)
        # The smallest of each kind stays where it was, open from the first
        # mission: a hundred robots die in one wave. The largest waits for all
        # but one of the tickets, and never the whole run, since the last one
        # may be the goal's own.
        if len(ranked) < 2:
            return 0
        share = rank / (len(ranked) - 1)
        return round(share * (mission_count - 1))

    def _deploy_rule(self, mission: data.Mission) -> Callable[[CollectionState], bool]:
        ticket = data.TICKET_NAMES[mission.id]
        requirement: Requirement = REQUIREMENTS[mission.difficulty]
        player = self.player
        per_class = bool(self.options.class_weapon_slots.value)
        any_order = self.options.class_weapon_slots.value == ANY_ORDER

        classes_gate = self.options.class_unlock_importance.current_key == "progression"
        slots_gate = self.options.weapon_slot_importance.current_key == "progression"

        def has_slots(state: CollectionState, class_name: str) -> bool:
            # Its free first slot, plus the ones it has earned: copies of one
            # item, or that many of its named slots.
            if any_order:
                names = data.CLASS_NAMED_SLOT_ITEMS[class_name]
                return sum(state.has(name, player) for name in names) >= requirement.slots - 1
            return state.has(data.CLASS_SLOT_ITEMS[class_name], player, requirement.slots - 1)

        def deployable_classes(state: CollectionState) -> int:
            # A class counts once it is held with the slots the tier asks for.
            # An item that is not progression never counts in logic, so only
            # what gates is asked for.
            return sum(
                1
                for class_name in data.CLASS_NAMES
                if (not classes_gate or state.has(class_name, player))
                and (not slots_gate or has_slots(state, class_name))
            )

        def can_deploy(state: CollectionState) -> bool:
            ticket_ready = (
                self.options.mission_ticket_importance.current_key != "progression"
                or state.has(ticket, player)
            )
            if per_class:
                ready = deployable_classes(state) >= requirement.classes
                classes_ready = slots_ready = ready
            else:
                classes_ready = (
                    self.options.class_unlock_importance.current_key != "progression"
                    or state.has_group("Classes", player, requirement.classes)
                )
                slots_ready = (
                    self.options.weapon_slot_importance.current_key != "progression"
                    or state.has(data.PROGRESSIVE_WEAPON_SLOT, player, requirement.slots)
                )
            buffs_ready = (
                mission is self.start_mission
                or self.options.weapon_buff_importance.current_key != "progression"
                or state.has_group("Weapon Buffs", player, BUFF_REQUIREMENTS[mission.difficulty])
            )
            return ticket_ready and classes_ready and slots_ready and buffs_ready

        return can_deploy

    def _final_boss_rule(self) -> Callable[[CollectionState], bool]:
        player = self.player
        if self.options.medal_on_clear.value:
            medal = data.MEDAL_NAMES[self.goal_mission.id]
            return lambda state: state.has(medal, player)
        goal = f"{self.goal_mission.name} Complete"
        return lambda state: state.can_reach_location(goal, player)

    def _missionsanity_rule(self) -> Callable[[CollectionState], bool]:
        target = self.missionsanity_target
        player = self.player
        if self.options.medal_on_clear.value:
            medals = tuple(data.MEDAL_NAMES[mission.id] for mission in self.missions)
            return lambda state: state.has_from_list_unique(medals, player, target)
        clears = [f"{mission.name} Complete" for mission in self.missions]
        return lambda state: (
            sum(state.can_reach_location(clear, player) for clear in clears) >= target
        )
