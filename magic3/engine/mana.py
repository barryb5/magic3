"""Finds a way to pay a mana cost."""
import itertools
from collections import Counter


def plan_payment(cost, pool, sources):
    """How to pay this cost, or None if it can't be paid.

    cost     symbols, e.g. ["2", "G/W"]
    pool     unspent mana, e.g. ["G"]
    sources  object ID -> its mana abilities, each listing alternatives, e.g. {"adds": [["W"], ["U"]]}.
             An ability may cost mana itself, e.g. {"cost": ["1"], "adds": [["W", "U"]]}.

    The answer has `steps`, the abilities to use in order, each with the mana to `spend` on its own cost first,
    and `spend`, the mana that then pays the cost.
    """
    plain = [[(None, [mana])] for mana in pool]
    filters = []  # lands with an ability that costs mana, as (choices that are free, choices that aren't)
    for abilities in sources.values():
        abilities = sorted(abilities, key=lambda ability: not _helps(ability))
        choices = [(ability, mana) for ability in abilities for mana in ability["adds"]]
        free = [c for c in choices if not c[0].get("cost")]
        costed = [c for c in choices if c[0].get("cost")]
        if costed:
            filters.append((free, costed))
        else:
            plain.append(free)
    for need in _needs(cost, None):
        if (plan := _solve(need, plain, filters, frozenset(range(len(filters))), set())) is not None:
            def spent_on(payer):
                return [unit for *_, spent, _ in plan for unit, on in spent if on == payer]
            # The plan was built from the cost backwards, so mana that pays for other mana comes last in it.
            steps = [{"ability": ability, "mana": mana, "spend": spent_on(name)}
                     for ability, mana, _, name in reversed(plan) if ability]
            return {"steps": steps, "spend": spent_on(None)}
    return None


def _helps(ability):
    """Whether its mana is only for spells such as this one and does something for them, as "that spell can't be countered".
    The player can't tap it for that beforehand, so it is used whenever it can be."""
    return "only" in ability and "rider" in ability


def _needs(cost, payer):
    """Each way to read a cost, as (symbol, payer) -> amount. The payer is the filter land it is for, if any."""
    for meaning in itertools.product(*[_meanings(symbol) for symbol in cost]):
        need = Counter()
        for part in meaning:
            need.update({(symbol, payer): n for symbol, n in part.items()})
        yield need


def _meanings(symbol):
    """The ways to pay one symbol. X and Phyrexian mana are settled before this; snow is not supported yet."""
    if symbol.isdigit():
        return [{"generic": int(symbol)}]
    parts = symbol.split("/")
    if not all(part.isdigit() or part in "WUBRGC" for part in parts):
        return []
    return [{"generic": int(part)} if part.isdigit() else {part: 1} for part in parts]


def _solve(need, plain, filters, unused, failed):
    """Pays from ordinary sources if possible, and otherwise adds one filter land and pays for that too."""
    state = (frozenset((+need).items()), unused)
    if state in failed:
        return None
    # Mana that does something for this spell first, then the least flexible, and lands that make extra mana last.
    choices = sorted(plain + [filters[i][0] for i in unused if filters[i][0]],
                     key=lambda choice: (not any(ability and _helps(ability) for ability, _ in choice), len(choice), any(ability and "bonuses" in ability for ability, _ in choice)))
    if (plan := _search(choices, 0, need, set())) is not None:
        return plan
    for i in sorted(unused):
        for ability, mana in filters[i][1]:
            left, spent = _spend(mana, need)
            for its_cost in _needs(ability["cost"], i) if spent else ():
                rest = _solve(left + its_cost, plain, filters, unused - {i}, failed)
                if rest is not None:
                    return [(ability, mana, spent, i), *rest]
    failed.add(state)
    return None


def _spend(mana, need):
    """Puts each unit of mana towards what is still needed. Returns what is left and [(unit, payer)]."""
    left, spent = need.copy(), []
    for unit in mana:
        key = next((k for k in left if k[0] == unit and left[k]), None) or \
            next((k for k in left if k[0] == "generic" and left[k]
                 and (unit != "waterbend" or k[1] is None)), None)
        if key:
            left[key] -= 1
            spent.append((unit, key[1]))
    return left, spent


def _search(choices, index, need, failed):
    need = +need
    if not need:
        return []
    state = (index, frozenset(need.items()))
    if index == len(choices) or state in failed:
        return None
    for ability, mana in choices[index]:
        left, spent = _spend(mana, need)
        if spent and (rest := _search(choices, index + 1, left, failed)) is not None:
            return [(ability, mana, spent, "plain"), *rest]
    if (rest := _search(choices, index + 1, need, failed)) is not None:
        return rest
    failed.add(state)
    return None
