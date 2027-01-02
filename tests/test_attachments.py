"""Auras and Equipment: made-up cards for the shared rules, then the real Auras. Most tests name the rule they cover."""
import copy
import re
import unittest
from unittest import mock

from magic3.engine import attachments
from magic3.engine.game import Game
from magic3.engine.rules import RULES as RULE_FILES, STATED, ClipsRules, _split
from tests.test_card_rules import DECK
from tests.test_combat import COMBAT, attack, block, fight
from tests.test_engine import card, names, run
from tests.test_targets import SpellCase


def aura(name, color="W", **more):
    data = card(name, "Enchantment", f"{{{color}}}", subtypes=["Aura"], **more)
    data["faces"][0]["colors"] = [color]
    return data


def creature(name, power, toughness, **more):
    return card(name, "Creature", "{W}", pt=(power, toughness), **more)


MADE_UP = {
    "bear": creature("Bear", 2, 2),
    "elf": creature("Elf", 1, 1, keywords=["Trample"]),
    "golem": card("Golem", "Artifact Creature", "{1}", pt=(3, 3)),
    "slippery": creature("Slippery", 1, 1, keywords=["Hexproof"]),
    "shrouded": creature("Shrouded", 1, 1, keywords=["Shroud"]),
    "strength": aura("Strength"),
    "pacifism": aura("Pacifism"),
    "leash": aura("Leash"),
    "theft": aura("Theft", "U"),
    "curse": aura("Curse", "U"),
    "farewell-gift": aura("Farewell Gift"),
    "sword": card("Sword", "Artifact", "{1}", subtypes=["Equipment"]),
    "greaves": card("Greaves", "Artifact", "{1}", subtypes=["Equipment"]),
    "germ-suit": card("Germ Suit", "Artifact", "{1}", subtypes=["Equipment"]),
    "magnet": card("Magnet", "Instant", "{W}"),
    "wake": card("Wake", "Enchantment", "{1}"),
    "guarded": creature("Guarded", 2, 2, keywords=["Ward 2"]),
    "bolt": card("Bolt", "Instant", "{W}"),
}
RULES = """
(deffacts made-up
   (enchant (card strength) (types Creature))
   (enchant (card pacifism) (types Creature))
   (enchant (card leash) (types Creature) (controller you))
   (enchant (card theft) (types Creature))
   (enchant (card curse) (player TRUE))
   (enchant (card farewell-gift) (types Creature))
   (attached-gets (card strength) (operations layer 6 add-keywords flying layer 7c power 2 toughness 2))
   (attached-cant (card pacifism) (what attack))
   (attached-cant (card pacifism) (what block))
   (equip (card sword) (cost 1))
   (equip (card greaves))
   (equip (card germ-suit) (cost 2))
   (attached-gets (card sword) (operations layer 7c power 3))
   (attached-gets (card greaves) (operations layer 6 add-keywords haste shroud))
   (attached-gets (card germ-suit) (operations layer 7c power 1 toughness 1))
   (needs-target (card magnet))
   (needs-target (card bolt)))

(defrule theft (logical (permanent (id ?p) (card theft) (controller ?c) (timestamp ?t) (attached-to ~nil) (left FALSE))) =>
   (assert (effect (source ?p) (timestamp ?t) (duration source) (affects attached source) (operations layer 2 controller ?c))))
(defrule curse (happened (id ?e) (action begin-step) (step upkeep) (player ?o))
   (permanent (id ?p) (card curse) (controller ?c) (attached-player ?o)) =>
   (assert (trigger-pending (ability curse) (source ?p) (controller ?c) (event ?e) (about ?o))))
(defrule curse-resolve (resolving (ability curse) (about ?o)) => (assert (todo (action lose-life) (player ?o) (amount 1))))
(defrule gift (happened (id ?e) (was ?host) (from battlefield) (to graveyard))
   (permanent (id ?p) (card farewell-gift) (controller ?c) (attached-to ?host)) =>
   (assert (trigger-pending (ability gift) (source ?p) (controller ?c) (event ?e))))
(defrule gift-resolve (resolving (ability gift) (controller ?c)) => (assert (todo (action gain-life) (player ?c) (amount 5))))
(defrule sword-hits (happened (id ?e) (action damage) (combat TRUE) (source ?host) (player ~nil))
   (permanent (id ?p) (card sword) (controller ?c) (attached-to ?host)) =>
   (assert (trigger-pending (ability sword-hits) (source ?p) (controller ?c) (event ?e))))
(defrule sword-hits-resolve (resolving (ability sword-hits) (controller ?c)) =>
   (assert (todo (action gain-life) (player ?c) (amount 1))))
(defrule living-weapon (happened (id ?e) (action enter-battlefield) (object ?p)) (permanent (id ?p) (card germ-suit) (controller ?c)) =>
   (assert (trigger-pending (ability living-weapon) (source ?p) (controller ?c) (event ?e))))
(defrule living-weapon-resolve (resolving (ability living-weapon) (controller ?c)) =>
   (assert (todo (action create-token) (player ?c) (name "Germ") (types Creature) (subtypes Germ) (colors B) (power 0) (toughness 0)
                 (ability living-weapon-attach))))
(defrule living-weapon-attach (resolving (ability living-weapon-attach) (source ?p)) (chosen (object ?germ)) =>
   (assert (todo (action attach) (object ?p) (host ?germ))))
(defrule magnet-targets (picking (id ?id) (ability spell) (card magnet)) (permanent (id ?p) (types $? Creature $?)) =>
   (assert (may-pick (for ?id) (object ?p))))
(defrule magnet (resolving (ability spell) (card magnet)) (target (object ?p)) (permanent (id ?a) (attached-to ~nil)) =>
   (assert (todo (action attach) (object ?a) (host ?p))))
(defrule bolt-targets (picking (id ?id) (ability spell) (card bolt)) (permanent (id ?p) (types $? Creature $?)) =>
   (assert (may-pick (for ?id) (object ?p))))
(defrule bolt (resolving (ability spell) (card bolt) (object ?s)) (target (object ?o)) =>
   (assert (todo (action damage) (source ?s) (object ?o) (amount 3))))
"""


class AttachCase(SpellCase):
    def new_game(self, players=2, extra=""):
        deck = copy.deepcopy(DECK)
        deck["cards"].update(copy.deepcopy(MADE_UP))
        self.cards = deck["cards"]
        decks = [deck] * players
        self.game = Game(decks, rules=ClipsRules(decks, extra=RULES + extra))
        self.game.state.step = "main-1"

    def put(self, key, player=0, zone="battlefield", face=0, on=None):
        obj = self.game.state.add_card(player, key, self.cards[key], zone)
        obj.face, obj.ready = face, True
        if on is not None:
            obj.host = {"player": on} if isinstance(on, int) else {"object": on.id}
        return obj

    def settle(self, *choices):
        self.game.nap()  # let rules see what the test set up by hand
        run(self.game.settle(), *choices)

    def size(self, obj):
        seen = self.seen(obj)
        return seen["power"], seen["toughness"]

    def here(self, *objects):
        return [o.id in self.game.state.objects for o in objects]

    def offers(self, player=0, kind="activate"):
        self.game.nap()
        return {a.get("ability") or a["card"] for a in self.game.available_actions(player) if a["action"] == kind}

    def last(self):
        return self.game.state.permanents()[-1]

    def events(self, action):
        return [e for e in self.game.log if e["action"] == action]


class CheckedAgainTest(AttachCase):
    """State-based actions ask rules again what Auras and Equipment may be on only if something has changed since the last check.
    These don't nap in between, which would hide a stale answer."""

    def again(self):
        run(self.game.settle())

    def post(self, **effect):
        self.game.board.post("effect", source=None, timestamp=self.game.state.next_timestamp(), duration="turn", **effect)

    def asked(self):
        """How often rules are run during a check."""
        with mock.patch.object(self.game.rules, "run", wraps=self.game.rules.run) as ran:
            self.again()
        return ran.call_count

    def test_rules_are_asked_again_only_after_a_change(self):
        bear = self.put("bear")
        self.put("strength", on=bear)
        self.settle()
        self.game.state.priority = 1
        self.assertEqual(self.asked(), 0)
        bear.tapped = True
        self.assertGreater(self.asked(), 0)
        self.assertEqual(self.asked(), 0)

    def test_no_rule_reads_who_has_priority(self):
        for path in [*RULE_FILES.rglob("*.clp"), *(RULE_FILES.parent / "parser").glob("*.py")]:
            self.assertNotRegex(path.read_text(encoding="utf-8"), r"\(priority ", path.name)

    def test_rules_are_not_asked_again_after_a_change_that_they_do_not_answer_by(self):
        bear = self.put("bear")
        strength = self.put("strength", on=bear)
        self.settle()
        with mock.patch.object(attachments, "possible_hosts", wraps=attachments.possible_hosts) as asked:
            bear.tapped = True
            self.again()
            self.game.state.players[1].life -= 3
            self.game.state.step = "main-2"
            self.again()
            self.assertEqual(asked.call_count, 0)
            strength.host = {"object": self.put("elf").id}  # which the last answer didn't have
            self.again()
            self.assertGreater(asked.call_count, 0)
        self.assertEqual(self.here(strength), [True])

    def test_what_a_note_lets_an_aura_enchant_counts(self):
        """As for Necromancy, which has no enchant fact."""
        self.new_game(extra="""
            (defrule necromancy-can-enchant
               (picking (id ?id) (ability attach) (source ?self))
               (note (name necromancy) (data ?self ?creature))
               (permanent (id ?creature) (types $? Creature $?) (left FALSE)) =>
               (assert (may-pick (for ?id) (object ?creature))))
            (defrule on-a-bear (logical (turn (step main-1)) (permanent (id ?p) (card odd)) (permanent (id ?on) (card bear))) =>
               (assert (note (name necromancy) (data ?p ?on))))
            (defrule on-an-elf (logical (turn (step main-2)) (permanent (id ?p) (card odd)) (permanent (id ?on) (card elf))) =>
               (assert (note (name necromancy) (data ?p ?on))))""")
        self.cards["odd"] = aura("Odd")
        bear, elf = self.put("bear"), self.put("elf")
        odd = self.put("odd", on=bear)
        self.settle()
        self.assertEqual(self.here(odd), [True])
        odd.host, self.game.state.step = {"object": elf.id}, "main-2"  # only running the rules shows that the note changes
        self.again()
        self.assertEqual(self.here(odd), [True])
        self.game.state.step = "upkeep"
        self.again()
        self.assertEqual(self.here(odd), [False])

    def test_no_rule_about_attaching_reads_more_than_is_compared(self):
        """If this fails, add what the rule reads to attachments._read_to_attach."""
        slots = {"permanent": {"id", "controller", "left", "types", "subtypes", "keywords"}, "player": {"id"}, "note": {"name", "data"}}
        functions = {"and", "or", "eq", "neq", "not", "any-of", "right-player", "protected"}  # these only look at what they are given
        # These are for an ability whose name is never attach.
        others = {"crew-choices", "teamwork-choices", "room-targets-creature", "oubliette-choices"}
        fixture = RULE_FILES.parent.parent / "tests" / "fixtures" / "parsed_cards.clp"
        found = set()
        for path in [*RULE_FILES.rglob("*.clp"), fixture]:
            for rule in _split(path.read_text(encoding="utf-8")):
                picking = re.search(r"\(picking\b((?: *\([^()]*\))*)", rule.split("=>")[0])
                if not rule.startswith("(defrule") or not picking or "(targeted TRUE)" in picking[1]:
                    continue
                name, ability = rule.split()[1], re.search(r"\(ability ([^)]*)\)", picking[1])
                if name in others or ability and not ability[1].startswith("?") and "attach" not in ability[1].split("|"):
                    continue
                found.add(name)
                when = rule.split("=>")[0]
                for test in re.findall(r"\(test .*", when):
                    self.assertLessEqual(set(re.findall(r"\(([a-z][\w-]*)", test)) - {"test"}, functions, name)
                for kind, body in re.findall(r"\(([a-z][\w-]*)((?:\s*\([^()]*\))+)\)", re.sub(r"\(test .*", "", when)):
                    if kind in ("picking", "may-pick", "logical", "not", "exists", "and", "or") or kind in STATED:
                        continue
                    self.assertIn(kind, slots, name)
                    self.assertLessEqual(set(re.findall(r"\(([\w-]+)", body)), slots[kind], name)
                for note in re.findall(r"\(note [^\n]*", when):
                    self.assertIn(re.search(r"\(name ([\w-]+)\)", note)[1], attachments.ATTACH_NOTES, name)
        self.assertEqual(found, {"enchant-permanent", "enchant-player", "equipment-goes-on-creatures", "player-protected",
                                 "protection-from-targeting-and-attaching", "necromancy-can-enchant"})

    def test_702_16c_an_aura_goes_when_its_host_gains_protection(self):
        for by_hand in (False, True):
            self.new_game()
            golem = self.put("golem")
            strength, sword = self.put("strength", on=golem), self.put("sword", on=golem)
            self.settle()
            if by_hand:  # the whiteboard doesn't show this yet
                golem.granted = ["protection-from-W"]
            else:
                self.post(affects=[golem.id], operations={"6": {"add-keywords": ["protection-from-W"]}})
            self.again()
            self.assertEqual((self.here(strength), sword.host), ([False], {"object": golem.id}), by_hand)

    def test_702_16d_equipment_comes_off_when_it_becomes_a_colour_its_host_is_protected_from(self):
        golem = self.put("golem")
        golem.granted = ["protection-from-W"]
        sword = self.put("sword", on=golem)
        self.settle()
        self.assertEqual(sword.host, {"object": golem.id})
        self.post(affects=[sword.id], operations={"5": {"set-colors": ["W"]}})
        self.again(), self.again()  # the first shows rules its new colour, and the second asks with it
        self.assertIsNone(sword.host)

    def test_702_16d_its_colour_counts_though_nothing_else_has_changed(self):
        golem = self.put("golem")
        golem.granted = ["protection-from-W"]
        sword = self.put("sword", on=golem)
        self.settle()
        self.assertEqual(sword.host, {"object": golem.id})
        self.post(affects=[sword.id], operations={"5": {"set-colors": ["W"]}})
        self.game.nap()
        self.again()
        self.assertIsNone(sword.host)

    def test_704_5m_and_n_attachments_go_when_their_host_is_no_longer_a_creature(self):
        golem = self.put("golem")
        strength, sword = self.put("strength", on=golem), self.put("sword", on=golem)
        self.settle()
        self.post(affects=[golem.id], operations={"4": {"remove-types": ["Creature"]}})
        self.again()
        self.assertEqual((self.here(strength), sword.host), ([False], None))

    def test_704_5m_an_aura_goes_when_control_of_either_changes(self):
        for moved in ("host", "aura"):
            self.new_game()
            golem = self.put("golem")
            leash = self.put("leash", on=golem)  # enchant creature you control
            self.settle()
            (golem if moved == "host" else leash).controller = 1
            self.again()
            self.assertEqual(self.here(leash), [False], moved)

    def test_301_5c_equipment_that_becomes_a_creature_comes_off(self):
        sword = self.put("sword", on=self.put("bear"))
        self.settle()
        self.post(affects=[sword.id], operations={"4": {"add-types": ["Creature"]}, "7b": {"power": 1, "toughness": 1}})
        self.again()
        self.assertIsNone(sword.host)

    def test_704_5m_an_attachment_moved_since_the_last_check_is_checked(self):
        mine, theirs = self.put("golem"), self.put("golem", 1)
        leash = self.put("leash", on=mine)
        self.settle()
        leash.host = {"object": theirs.id}
        self.again()
        self.assertEqual(self.here(leash), [False])

    def test_704_5m_an_aura_goes_when_its_host_phases_out_or_leaves_without_it(self):
        for zone in ("phased-out", "exile"):
            self.new_game()
            golem = self.put("golem")
            strength = self.put("strength", on=golem)
            self.settle()
            self.game.state.zone("battlefield").remove(golem.id)
            golem.zone = zone
            self.game.state.zone(zone).append(golem.id)
            self.again()
            self.assertEqual(self.here(strength), [False], zone)

    def test_702_16j_an_aura_goes_when_the_player_it_enchants_gains_protection_from_everything(self):
        self.new_game(extra="""
            (defrule haven (happened (action begin-step) (player ?p)) => (assert (note (name player-protected) (data ?p))))""")
        curse = self.put("curse", on=1)
        self.settle()
        self.assertEqual(self.here(curse), [True])
        self.game.happened("begin-step", step="main-1", player=1)
        self.game._react()
        self.again()
        self.assertEqual(self.here(curse), [False])

    def test_800_4a_an_aura_goes_when_the_player_it_enchants_has_left(self):
        self.new_game(3)
        curse = self.put("curse", on=1)
        self.settle()
        self.game.state.players[1].lost = True
        self.again()
        self.assertEqual(self.here(curse), [False])

    def test_what_rules_make_of_the_turn_counts(self):
        """No fact about the host has changed when the check begins. Only running the rules shows its protection."""
        self.new_game(extra="""
            (defrule late-shelter (logical (turn (step main-2)) (permanent (id ?p) (card golem) (timestamp ?t))) =>
               (assert (effect (source ?p) (timestamp ?t) (duration source) (affects ?p) (operations layer 6 add-keywords protection-from-W))))""")
        strength = self.put("strength", on=self.put("golem"))
        self.settle()
        self.assertEqual(self.here(strength), [True])
        self.game.state.step = "main-2"
        self.again()
        self.assertEqual(self.here(strength), [False])

    def passes(self):
        """The first player is offered actions and passes. Stops as the next is offered theirs, with how often attachments were checked."""
        steps = self.game.priority()
        next(steps)
        with mock.patch.object(attachments, "hosts_to_keep", wraps=attachments.hosts_to_keep) as checked:
            self.assertEqual(steps.send(0).player, 1)
        return checked.call_count

    def test_704_3_nothing_is_checked_again_when_a_player_only_passed(self):
        for worn in (False, True):
            self.new_game()
            bear = self.put("bear")
            if worn:
                self.put("strength", on=bear)
            self.game.nap()
            self.assertEqual(self.passes(), 0, worn)

    def test_704_3_what_an_offer_sets_off_is_checked_after_a_pass(self):
        for worn in (False, True):
            self.new_game(extra="""
                (defrule cursed-offer (action (action cast)) (permanent (id ?p) (card golem)) =>
                   (assert (effect (source ?p) (timestamp 1) (duration turn) (affects ?p) (operations layer 7c toughness -5))))""")
            golem, bear = self.put("golem"), self.put("bear")
            if worn:
                self.put("sword", on=bear)
            self.put("magnet", zone="hand")
            self.game.state.players[0].pool = ["W"]
            self.game.nap()
            self.passes()
            self.assertEqual(self.here(golem, bear), [False, True], worn)

    def test_704_3_a_check_that_was_out_of_date_is_made_again_after_a_pass(self):
        """The check itself shows rules the sword's new colour, too late for what they answered then."""
        golem = self.put("golem")
        golem.granted = ["protection-from-W"]
        sword = self.put("sword", on=golem)
        self.settle()
        self.post(affects=[sword.id], operations={"5": {"set-colors": ["W"]}})
        self.passes()
        self.assertIsNone(sword.host)


class AuraTest(AttachCase):
    def test_303_4a_an_aura_spell_targets_and_enters_attached(self):
        self.towers(1), self.hand("strength")
        self.assertEqual(self.castable(), set())  # nothing to enchant
        mine, theirs = self.put("bear"), self.put("bear", 1)
        self.play_out("Cast Strength", f"#{theirs.id}")
        self.assertEqual(self.last().host, {"object": theirs.id})
        self.assertEqual((self.size(mine), self.size(theirs)), ((2, 2), (4, 4)))
        self.assertIn("flying", self.seen(theirs)["keywords"])

    def test_608_3b_an_aura_whose_target_has_gone_goes_to_the_graveyard(self):
        self.towers(1), self.towers(1, 1), self.hand("strength"), self.hand("bolt", 1)
        bear = self.put("bear")
        self.play_out("Cast Strength", f"#{bear.id}", "Pass", "Cast Bolt", f"#{bear.id}")
        self.assertEqual(names(self.game, "graveyard", 0), ["bear", "strength"])
        self.assertEqual(self.events("attach"), [])

    def test_704_5m_an_aura_goes_when_what_it_enchants_does(self):
        bear = self.put("bear")
        on_it = self.put("strength", 1, on=bear)
        self.do({"action": "destroy", "object": bear.id})
        self.settle()
        self.assertEqual(names(self.game, "graveyard", 1), ["strength"])
        self.assertEqual(self.here(on_it), [False])

    def test_704_5m_an_aura_goes_when_it_may_no_longer_enchant_that(self):
        golem = self.put("golem")
        leash = self.put("leash", on=golem)
        self.settle()
        self.assertEqual(self.here(leash), [True])
        self.put("theft", 1, on=golem)  # "creature you control" no longer fits
        self.settle()
        self.assertEqual(self.here(leash), [False])

    def test_effects_end_when_the_aura_leaves(self):
        bear = self.put("bear")
        strength = self.put("strength", on=bear)
        self.assertEqual(self.size(bear), (4, 4))
        self.do({"action": "move", "object": strength.id, "to": "hand"})
        self.assertEqual(self.size(bear), (2, 2))

    def test_a_creature_kept_alive_by_an_aura_dies_without_it(self):
        bear = self.put("bear")
        strength = self.put("strength", on=bear)
        bear.damage = 3
        self.settle()
        self.assertEqual(self.here(bear), [True])
        self.do({"action": "destroy", "object": strength.id})
        self.settle()
        self.assertEqual(self.here(bear), [False])

    def test_303_4f_an_aura_not_cast_is_put_on_something_its_controller_picks(self):
        first, second = self.put("bear"), self.put("slippery", 1)
        found = self.put("strength", zone="graveyard")
        self.do({"action": "move", "object": found.id, "to": "battlefield"}, choices=[f"#{second.id}"])
        self.assertEqual(self.last().host, {"object": second.id})  # it doesn't target, so hexproof is no help
        self.assertEqual(self.size(first), (2, 2))

    def test_303_4g_an_aura_with_nothing_to_enchant_stays_where_it_is(self):
        found = self.put("strength", zone="graveyard")
        self.do({"action": "move", "object": found.id, "to": "battlefield"})
        self.assertEqual(self.here(found), [True])

    def test_303_4f_an_aura_cannot_go_on_something_entering_with_it(self):
        bear, found = self.put("bear", zone="graveyard"), self.put("strength", zone="graveyard")
        self.do(*({"action": "move", "object": o.id, "to": "battlefield"} for o in (bear, found)))
        self.assertEqual(names(self.game, "battlefield"), ["bear"])
        self.assertEqual(self.here(found), [True])

    def test_enchant_player(self):
        self.towers(1), self.hand("curse")
        self.play_out("Cast Curse", "Player 1")
        curse = self.last()
        self.assertEqual(curse.host, {"player": 1})
        self.game.happened("begin-step", step="upkeep", player=1)
        self.game._react()
        self.settle()
        run(self.game.resolve_top())
        self.assertEqual((self.life(0), self.life(1)), (40, 39))

    def test_an_aura_goes_when_the_player_it_enchants_loses(self):
        self.new_game(3)
        curse = self.put("curse", on=1)
        self.do({"action": "lose-game", "player": 1, "reason": "0 life"})
        self.settle()
        self.assertEqual(self.here(curse), [False])

    def test_pacifism_stops_attacking_and_blocking(self):
        calm, bear, wall = self.put("bear"), self.put("bear"), self.put("bear", 1)
        self.put("pacifism", 1, on=calm), self.put("pacifism", on=wall)
        asked = fight(self.game, attack(bear))
        self.assertEqual({o.data.get("object") for d in asked if d.kind == "attack" for o in d.options}, {bear.id, None})
        self.assertNotIn("block", [d.kind for d in asked])

    def test_dies_triggers_see_what_was_enchanted_even_if_both_go_together(self):
        for together in (False, True):
            self.new_game()
            bear = self.put("bear")
            gift = self.put("farewell-gift", on=bear)
            self.do(*({"action": "destroy", "object": o.id} for o in ([bear, gift] if together else [bear])))
            self.settle()
            run(self.game.resolve_top())
            self.assertEqual(self.life(0), 45, together)

    def test_613_7e_a_later_aura_wins_and_moving_one_makes_it_later(self):
        self.new_game(extra="""
            (deffacts more (attached-gets (card leash) (operations layer 7b power 1 toughness 1))
                           (attached-gets (card pacifism) (operations layer 7b power 5 toughness 5)))""")
        bear, other = self.put("bear"), self.put("bear")
        leash = self.put("leash", on=bear)
        self.put("pacifism", on=bear)
        self.assertEqual(self.size(bear), (5, 5))
        for host in (other, bear):
            self.do({"action": "attach", "object": leash.id, "host": host.id})
        self.assertEqual(self.size(bear), (1, 1))

    def test_701_3_an_aura_stays_put_if_it_cannot_move_there(self):
        bear, theirs = self.put("bear"), self.put("bear", 1)
        leash = self.put("leash", on=bear)
        for host in (theirs.id, bear.id, 9999):
            self.do({"action": "attach", "object": leash.id, "host": host})
            self.assertEqual(leash.host, {"object": bear.id})
        self.assertEqual(self.events("attach"), [])

    def test_a_copied_aura_spell_becomes_a_token(self):
        bear = self.put("bear")
        spell = self.on_stack("strength", 0, targets=[{"object": bear.id, "slot": 1, "mode": None}])
        self.do({"action": "copy", "object": spell.id, "player": 0})
        run(self.game.resolve_top()), run(self.game.resolve_top()), self.settle()
        self.assertEqual(self.size(bear), (6, 6))

    def test_taking_control_makes_a_creature_summoning_sick(self):
        self.towers(1), self.hand("theft")
        self.lands("island", 1)
        bear = self.put("bear", 1)
        self.play_out("Cast Theft", f"#{bear.id}")
        self.assertEqual(self.seen(bear)["controller"], 0)
        asked = fight(self.game)
        self.assertNotIn("attack", [d.kind for d in asked])


class ProtectionTest(AttachCase):
    def grant(self, obj, *keywords):
        self.game.board.post("effect", source=None, timestamp=self.game.state.next_timestamp(), duration="turn",
                             affects=[obj.id], operations={"6": {"add-keywords": list(keywords)}})

    def test_702_16c_protection_removes_an_aura_of_that_colour_only(self):
        bear = self.put("bear")
        white, blue = self.put("strength", on=bear), self.put("theft", on=bear)
        self.grant(bear, "protection-from-U")
        self.settle()
        self.assertEqual(self.here(white, blue), [True, False])

    def test_702_16c_protection_stops_an_aura_being_put_on_it(self):
        bear, found = self.put("bear"), self.put("strength", zone="graveyard")
        self.grant(bear, "protection-from-W")
        self.do({"action": "move", "object": found.id, "to": "battlefield"})
        self.assertEqual(self.here(found), [True])

    def test_shroud_stops_everyone_targeting_it(self):
        self.towers(1), self.towers(1, 1)
        self.hand("strength"), self.hand("strength", 1), self.put("shrouded")
        self.assertEqual((self.castable(), self.castable(1)), (set(), set()))


class EquipmentTest(AttachCase):
    def test_702_6a_equip_attaches_to_your_creature(self):
        sword, bear, theirs = self.put("sword"), self.put("bear"), self.put("bear", 1)
        self.assertEqual(self.offers(), set())  # it costs {1}
        self.towers(1)
        asked = self.play_out("Activate Sword", f"#{bear.id}")
        self.assertEqual([o.data.get("object") for d in asked if d.kind == "target" for o in d.options], [bear.id])
        self.assertEqual((self.size(bear), self.size(theirs)), ((5, 2), (2, 2)))
        self.assertEqual(sword.host, {"object": bear.id})

    def test_702_6a_equip_only_when_a_sorcery_could_be_cast(self):
        self.put("greaves"), self.put("bear")
        self.assertEqual(self.offers(), {"equip"})
        self.game.state.step = "upkeep"
        self.assertEqual(self.offers(), set())

    def test_equipping_again_moves_it(self):
        sword, first, second = self.put("sword"), self.put("bear"), self.put("elf")
        sword.host = {"object": first.id}
        self.towers(1)
        self.play_out("Activate Sword", f"#{second.id}")
        self.assertEqual((self.size(first), self.size(second)), ((2, 2), (4, 1)))
        self.assertEqual([(e["object"], e["host"]) for e in self.events("unattach")], [(sword.id, first.id)])

    def test_704_5n_equipment_stays_when_its_creature_goes(self):
        sword, bear = self.put("sword"), self.put("bear")
        sword.host = {"object": bear.id}
        self.do({"action": "destroy", "object": bear.id})
        self.settle()
        self.assertEqual((self.here(sword), sword.host), ([True], None))

    def test_704_5n_equipment_falls_off_what_stops_being_a_creature(self):
        sword, bear = self.put("sword"), self.put("bear")
        sword.host = {"object": bear.id}
        self.game.board.post("effect", source=None, timestamp=self.game.state.next_timestamp(), duration="turn",
                             affects=[bear.id], operations={"4": {"set-types": ["Artifact"]}})
        self.settle()
        self.assertEqual(sword.host, None)

    def test_301_5c_equipment_that_becomes_a_creature_falls_off(self):
        sword, bear = self.put("sword"), self.put("bear")
        sword.host = {"object": bear.id}
        self.game.board.post("effect", source=None, timestamp=self.game.state.next_timestamp(), duration="turn",
                             affects=[sword.id], operations={"4": {"add-types": ["Creature"]}, "7b": {"toughness": 1}})
        self.settle()
        self.assertEqual((self.here(sword), sword.host), ([True], None))

    def test_equipment_stays_on_a_creature_its_controller_loses(self):
        sword, bear = self.put("sword"), self.put("bear")
        sword.host = {"object": bear.id}
        self.put("theft", 1, on=bear)
        self.settle()
        self.assertEqual((sword.host, self.size(bear)), ({"object": bear.id}, (5, 2)))

    def test_shroud_from_equipment_stops_a_second_equip(self):
        greaves, bear = self.put("greaves"), self.put("bear")
        greaves.host = {"object": bear.id}
        self.towers(1), self.put("sword")
        self.assertEqual(self.offers(), set())

    def test_equipped_creature_triggers(self):
        sword, bear = self.put("sword"), self.put("bear")
        sword.host = {"object": bear.id}
        fight(self.game, attack(bear))
        self.assertEqual((self.life(0), self.life(1)), (41, 35))

    def test_living_weapon_makes_a_germ_wearing_it(self):
        self.play("germ-suit")
        self.settle()
        run(self.game.resolve_top())
        self.settle()
        germ = self.last()
        self.assertEqual((germ.printed["name"], self.size(germ)), ("Germ", (1, 1)))

    def play(self, key):
        found = self.put(key, zone="hand")
        self.do({"action": "move", "object": found.id, "to": "battlefield"})

    def test_an_effect_can_attach_without_targeting(self):
        sword, bear, other = self.put("sword"), self.put("bear"), self.put("bear", 1)
        sword.host = {"object": bear.id}
        self.towers(1), self.hand("magnet")
        self.play_out("Cast Magnet", f"#{other.id}")
        self.assertEqual(sword.host, {"object": other.id})


class WardTest(AttachCase):
    def test_702_21_ward_counters_unless_they_pay(self):
        for lands, answer, alive in ((1, (), True), (3, ("Pay",), False), (3, ("Don't",), True)):
            self.new_game()
            guarded = self.put("guarded", 1)
            self.towers(lands), self.hand("bolt")
            self.play_out("Cast Bolt", f"#{guarded.id}", "Pass", "Pass", *answer)
            self.assertEqual(self.here(guarded), [alive], (lands, answer))

    def test_ward_ignores_its_controller(self):
        guarded = self.put("guarded")
        self.towers(1), self.hand("bolt")
        self.play_out("Cast Bolt", f"#{guarded.id}")
        self.assertEqual(self.here(guarded), [False])


class RealAuraTest(AttachCase):
    def test_darksteel_mutation(self):
        god = self.put("sab-sunen-luxa-embodied", 1)
        self.towers(2), self.hand("darksteel-mutation")
        self.play_out("Cast Darksteel Mutation", f"#{god.id}")
        seen = self.seen(god)
        self.assertEqual((seen["types"], seen["subtypes"], seen["supertypes"]), (["Artifact", "Creature"], ["Insect"], ["Legendary"]))
        self.assertEqual((seen["keywords"], self.size(god)), (["indestructible"], (0, 1)))
        self.do({"action": "destroy", "object": god.id})
        self.assertEqual(self.here(god), [True])

    def test_darksteel_mutation_keeps_counters_and_later_abilities(self):
        elf = self.put("elf")
        earlier = self.put("strength", on=elf)
        self.put("darksteel-mutation", on=elf)
        elf.counters["+1/+1"] = 1
        self.assertEqual((self.size(elf), self.seen(elf)["keywords"]), ((3, 4), ["indestructible"]))
        self.do({"action": "destroy", "object": earlier.id})
        self.put("strength", on=elf)
        self.assertEqual(self.seen(elf)["keywords"], ["indestructible", "flying"])

    def test_darksteel_mutation_stops_abilities(self):
        spirit, sage = self.put("selfless-spirit"), self.put("gyre-sage")
        sage.counters["+1/+1"] = 2
        self.assertEqual((self.offers(), self.mana()), ({"selfless-spirit-1"}, ["GG"]))
        self.put("darksteel-mutation", on=spirit), self.put("darksteel-mutation", on=sage)
        self.assertEqual((self.offers(), self.mana()), (set(), []))

    def test_flickering_ward_protects_from_a_colour_but_stays(self):
        self.towers(1), self.towers(1, 1), self.hand("flickering-ward"), self.hand("bolt", 1)
        self.cards["bolt"]["faces"][0]["colors"] = ["W"]
        bear = self.put("bear")
        other = self.put("strength", on=bear)
        self.assertEqual(self.castable(1), {"bolt"})
        self.play_out("Cast Flickering Ward", f"#{bear.id}", "Pass", "Pass", "White")
        self.settle()
        self.assertEqual((names(self.game, "battlefield").count("flickering-ward"), self.here(other)), (1, [False]))
        self.assertEqual(self.castable(1), set())
        self.put("bear", 1)
        self.assertEqual(self.castable(1), {"bolt"})

    def test_flickering_ward_returns_to_hand(self):
        self.towers(1)
        ward = self.put("flickering-ward", on=self.put("bear"))
        self.assertIsNone(ward.color)
        self.play_out("Activate Flickering Ward")
        self.assertEqual(names(self.game, "hand", 0), ["flickering-ward"])

    def test_702_16n_two_flickering_wards_of_their_own_colour_remove_each_other(self):
        bear = self.put("bear")
        wards = [self.put("flickering-ward", on=bear) for _ in range(2)]
        wards[0].color = wards[1].color = "W"
        self.settle()
        self.assertEqual(self.here(*wards), [False, False])

    def test_flickering_ward_stops_blockers_and_damage_of_its_colour(self):
        bear, wall = self.put("bear"), self.put("bear", 1)
        wall.card.data["faces"][0]["colors"] = []
        self.put("flickering-ward", on=bear).color = "G"
        green = self.put("gyre-sage", 1)
        asked = fight(self.game, attack(bear))
        self.assertEqual({o.data.get("object") for d in asked if d.kind == "block" for o in d.options}, {wall.id, None})
        self.do({"action": "damage", "object": bear.id, "source": green.id, "amount": 9})
        self.assertEqual(bear.damage, 0)

    def sheltered(self, target):
        """Casts Sheltered by Ghosts on a Bear, exiling the target. Returns the Aura and the Bear."""
        bear = self.put("bear")
        self.towers(3), self.hand("sheltered-by-ghosts")
        self.play_out("Cast Sheltered by Ghosts", f"#{bear.id}", *["Pass"] * len(self.game.state.players), f"#{target.id}")
        return next(o for o in self.game.state.permanents() if o.key == "sheltered-by-ghosts"), bear

    def test_sheltered_by_ghosts_exiles_until_it_leaves(self):
        grid = self.put("sphere-grid", 1)
        self.put("command-tower", 1)
        shelter, bear = self.sheltered(grid)
        self.assertEqual(names(self.game, "exile"), ["sphere-grid"])
        self.assertEqual((self.size(bear), self.seen(bear)["keywords"]), ((3, 2), ["lifelink", "ward-2"]))
        self.do({"action": "destroy", "object": bear.id})
        self.assertEqual(names(self.game, "exile"), ["sphere-grid"])
        self.settle()
        self.assertEqual((names(self.game, "exile"), self.last().key, self.last().controller), ([], "sphere-grid", 1))
        self.assertEqual([n for n in self.game.board.facts("note") if n["name"] != "this-turn"], [])

    def test_610_3_nothing_is_exiled_if_sheltered_by_ghosts_has_already_left(self):
        grid, bear = self.put("sphere-grid", 1), self.put("bear")
        self.towers(2), self.towers(3, 1), self.hand("sheltered-by-ghosts"), self.hand("bolt", 1)
        self.play_out("Cast Sheltered by Ghosts", f"#{bear.id}", "Pass", "Pass", f"#{grid.id}",
                      "Pass", "Cast Bolt", f"#{bear.id}", "Pass", "Pass", "Pay")
        self.assertEqual(self.here(grid, bear), [True, False])

    def test_sheltered_by_ghosts_gives_the_card_back_if_its_owner_loses(self):
        self.new_game(3)
        grid = self.put("sphere-grid", 1)
        self.sheltered(grid)
        self.do({"action": "lose-game", "player": 0, "reason": "0 life"})
        self.assertEqual(names(self.game, "battlefield"), ["sphere-grid"])

    def test_an_aura_exiled_by_sheltered_by_ghosts_is_put_on_something_new(self):
        strength = self.put("strength", 1, on=self.put("bear", 1))
        shelter, bear = self.sheltered(strength)
        self.do({"action": "destroy", "object": shelter.id}, choices=[f"#{bear.id}"])
        self.assertEqual((self.last().key, self.last().host), ("strength", {"object": bear.id}))

    def test_stuck_in_summoners_sanctum_taps_and_holds(self):
        sage, idol = self.put("gyre-sage", 1), self.put("sword", 1)
        sage.counters["+1/+1"] = 1
        self.game.state.active = 1
        self.towers(3), self.hand("stuck-in-summoners-sanctum")
        self.assertEqual(self.mana(1), ["G"])
        asked = self.play_out("Pass", "Cast Stuck", f"#{sage.id}")
        targets = next(d for d in asked if d.kind == "target")
        self.assertEqual({o.data["object"] for o in targets.options}, {sage.id, idol.id})
        self.assertTrue(sage.tapped)
        idol.tapped = True
        self.game.state.steps = ["untap"]
        run(self.game._play_steps())
        self.assertEqual((sage.tapped, idol.tapped), (True, False))
        sage.tapped = False
        self.assertEqual(self.mana(1), [])

    def test_stuck_in_summoners_sanctum_stops_equip(self):
        self.put("bear"), self.put("stuck-in-summoners-sanctum", 1, on=self.put("greaves"))
        self.assertEqual(self.offers(), set())


if __name__ == "__main__":
    unittest.main()
