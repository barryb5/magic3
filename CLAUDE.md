# magic3

Plays real games of Magic: the Gathering to measure how consistent a Commander deck is. Python runs the game; cards are CLIPS rules.
The artifact for this project is the Claude Docs document "Magic simulator: goals and design": https://claude.ai/artifact/7nSjo2mxV9gYp29v13eFN7
It holds the design, what is and isn't built, and the status of tasks.

## Finding things

Don't read a whole file over about 300 lines. `card.py`, `effects.py`, `game.py`, `handlers.py` and `test_wordings.py` are 35,000 to
90,000 characters each. Look up the piece you need:

```bash
python -m magic3.lookup older_roles            # source of a function, class, constant, CLIPS rule or template
python -m magic3.lookup game.py                # outline of a file
python -m magic3.lookup "costs to block"       # best matches for some words
python -m magic3.lookup 702.103                # a rule of Magic, and the code and tests that name it
```

It takes several arguments at once, and needs only Python. For every use of a name, use grep.
Rule text shows only if you have saved the Comprehensive Rules as `reference/comprehensive-rules.txt`, which isn't in the repository.

## Map

| Where | What |
|---|---|
| `magic3/engine/game.py` | Turns, priority, casting, resolving, and what players are offered |
| `magic3/engine/handlers.py` | Carries out to-do lines: the only code that changes a game in play |
| `magic3/engine/announce.py`, `mana.py` | Modes, targets, X and costs; paying mana |
| `magic3/engine/combat.py`, `attachments.py`, `checks.py`, `layers.py` | Combat; Auras and Equipment; state-based actions; continuous effects |
| `magic3/engine/wording.py` | Changes to the words of a card, which are layer 3. Its new rules are read and loaded during the game |
| `magic3/engine/loops.py` | Notices a loop that nobody can stop, which is a draw |
| `magic3/engine/state.py`, `whiteboard.py`, `rules.py` | The game's data; the facts rules see; running CLIPS |
| `magic3/rules/1-facts.clp` | Every kind of fact and its fields. Look here before writing a rule |
| `magic3/rules/2-` to `7-*.clp` | Rules shared by many cards. All are loaded automatically |
| `magic3/rules/dungeons/*.clp` | The dungeon cards and the initiative. Loaded only for decks that venture |
| `magic3/rules/cards/*.clp` | Hand-written rules, one file per card face, for cards the parser can't read. They win over the parser |
| `magic3/parser/card.py`, `effects.py` | Oracle text to CLIPS: a card's lines and abilities; what an effect does |
| `magic3/parser/meanings.py` | Keywords that stand for a sentence the parser can read, such as persist |
| `magic3/parser/things.py`, `costs.py`, `words.py`, `ability.py` | Noun phrases; costs; known words; writing the rules out |
| `magic3/bot/roles.py`, `player.py` | What a card is for, from its text; how every bot attacks, blocks, reacts and chooses |
| `magic3/bot/styles.py` | The seven playstyles: aggro, control, value, big-spells, tribal (ramps into a commander that attacks with its tribe), punisher (hurts everybody each turn, for a commander that feeds on it) and copy-commander (ramps into a commander and copies it for its enters trigger). A deck's file names its own as `playstyle` |
| `magic3/server/` | A game that clients join over TCP, in JSON lines. `views.py` decides what each player may know: events not listed there aren't sent |
| `magic3/server/games.py` | Playing several games between bots at once, recording them, noticing what is odd in one, and saving those games as replay files |
| `magic3/server/league.py` | Which pod plays next when decks meet in every pod, and the leaderboard |
| `magic3/server/web.py`, `home.html`, `watch.html` | Watching them in a browser: the leaderboard and list of games, and the page that plays one back |
| `magic3/client.py` | The text client, which knows nothing of the engine |
| `magic3/importer/`, `magic3/report/` | Decklists to JSON, with the tokens the cards make (only for their pictures); the consistency report |

## How it works

The engine posts what is about to happen as `todo` facts. CLIPS rules change, erase or add to them, then a handler carries out what is
left and posts `happened`, which triggers answer with `trigger-pending`. Rules never change the game themselves.

## Conventions

- A card is read completely or refused, with the clauses that weren't understood.
- Parser wordings are added by class. No parser rule is for one card.
- Write the failing test first. Name the rule it covers, as in `test_702_103f_...`. Made-up cards are called "Tester".
- The engine skips work when nothing changed. So change a fact only through `Whiteboard.post`, `change` or `erase`, and replace card
  data rather than editing it. A new `GameObject` field that rules or viewers can see goes into the comparisons in `_shown` and `_from_card`
  (`layers.py`), `BESIDES`, `IN_PILE` and `_besides` (`game.py`), and `LAID` and `Views._card` (`views.py`); one of `Player`, into `SEATED`
  (`game.py`). State that decides what a player may do changes only in `carry_out`, or `Game.declined` is cleared.
  `PictureTest`, `PassedAgainTest`, `tests/test_layers.py` and `tests/test_remembered_answers.py` check for stale answers.
- Open text files with `encoding="utf-8"`: Windows doesn't by default.

## Commands

`clipspy` is needed for everything but the lookup: `python -m venv .venv`, then `pip install -r requirements.txt` inside it.

```bash
python -m unittest tests.test_bestow           # one file
python -m unittest                             # everything
ls tests/test_*.py | sed 's|/|.|; s|.py$||' | xargs -P 8 -n 1 python -m unittest 2>&1 | grep -E '^(Ran|OK|FAIL|ERROR: test)'   # faster
python -m magic3.engine decks/apology-tour-deck.json --turns 12
python -m magic3.parser decks/apology-tour-deck.json --card "Riot Control"
python -m magic3.report decks/apology-tour-deck.json --games 40 --workers 8
python -m magic3.report decks/apology-tour-deck.json --games 16 --workers 8 --bots   # four bots fight, so it is slower
```

To import a deck from Archidekt, give its link. Moxfield refuses programs, so copy the list on the deck's page first (More,
Download / Export, Copy for Moxfield):

```bash
python -m magic3.importer https://archidekt.com/decks/15446015/shelob_fr
python -m magic3.importer https://moxfield.com/decks/pdCERjB0fEuf2MTg3ihEWA --paste --playstyle tribal
```

To play in a terminal, run each of these in its own window (one client for each seat that no bot fills):

```bash
python -m magic3.server decks/apology-tour-deck.json --bots 3
python -m magic3.client
```

To watch bots in a browser, at http://127.0.0.1:7466, where a list shows 8 games (`--games 20` for more). Games in
which something odd happened are saved in `replays/`, which isn't in the repository, and the others are forgotten. With no decks, it only
shows the saved ones. A game can be paused and stepped back, and gets card pictures from Scryfall:

```bash
python -m magic3.server decks/apology-tour-deck.json decks/shelob-fr.json decks/fatass-creatures.json decks/grix-dix.json --watch
```

To let every set of four decks in `decks/` play in turn until you stop it, with a leaderboard on the same page. Results are added to
`replays/results.jsonl`, and the next run goes on from there. Delete that file to start the leaderboard again, such as after changing a bot:

```bash
python -m magic3.server --league --workers 10
```

When a change alters how saved cards are read, `SnapshotTest` fails. Check the difference, then save it with:
`python -m magic3.parser decks/apology-tour-deck.json tests/fixtures/parser_cards.json -o tests/fixtures/parsed_cards.clp`
