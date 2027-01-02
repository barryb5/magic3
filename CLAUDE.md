# magic3

Plays real games of Magic: the Gathering to measure how consistent a Commander deck is. Python runs the game; cards are CLIPS rules.
This file covers only how agents are assigned and the tools they have. Everything else about the project goes in the artifact.

The artifact for this project is the Claude Docs document "Magic simulator: goals and design": https://claude.ai/artifact/7nSjo2mxV9gYp29v13eFN7
It has four tabs. Read "Start here", then only the tab for the code you are changing:

| Tab | Covers |
| --- | --- |
| Start here | Goals, which tab to read, conventions for all code, and the status of tasks |
| Cards and parser | `magic3/importer/`, `magic3/parser/`, `magic3/rules/`, `decks/` |
| Engine | `magic3/engine/` |
| Bots, games and report | `magic3/bot/`, `magic3/server/`, `magic3/client.py`, `magic3/report/`, `magic3/brackets.py`, and how to watch, play and run the league |

## Assigning agents

- A coordinator runs one task and keeps its own section under "Tasks" in the "Start here" tab. Workers write the code, each in its own
  worktree.
- Coordinators and workers read "Start here" and the tab for their area before changing code, and no other tab unless the task needs it.
  Coordinators name the tab in every worker's brief.
- When a task is finished, its coordinator puts lasting facts and known gaps in the tab they belong to, correcting what is there.
  Whoever merges it cuts its section to one row in the table of merged tasks.
- These areas can usually be changed at the same time: cards (`magic3/parser/`, `magic3/engine/`, `magic3/rules/`), bots (`magic3/bot/`),
  games and league (`magic3/server/`), and decks (`magic3/importer/`, `decks/`). Work on the parser, engine and rules often overlaps, so give
  it to one coordinator.

## Tools

The Claude Docs tools read the artifact. Call `guide` with `topic.index` first. Reading the document lists its tabs, and each tab's text is
then read by the `content` id listed for it.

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

The artifact has the other commands: importing decks is in "Cards and parser"; playing, watching bots and the league are in "Bots, games
and report".
