"""Prints one piece of the project instead of a whole file:  python3 -m magic3.lookup older_roles 704.5z "ward cost"

Each argument is looked up by itself, as the first of these that it matches:
  a rule of Magic, such as 702.103 or 702.103f: its text, and the code that names it
  a file, such as game.py: one line for each thing in it
  a name: the source of that function, constant, or CLIPS rule or template; or a class with a list of its methods
  anything else: the places that best match those words
The files are read afresh each time, so nothing here can be out of date.
"""
import argparse
import ast
import re
import sqlite3
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RULES_TEXT = "reference/comprehensive-rules.txt"  # not in the repository: Wizards publishes it at magic.wizards.com/en/rules
SOURCES = ["magic3/**/*.py", "magic3/**/*.clp", "tests/*.py"]
MOST_SHOWN, MOST_FOUND = 3, 12


@dataclass
class Piece:
    path: str
    line: int
    name: str  # "" for the file itself
    summary: str
    text: str

    def __str__(self):
        where = f"{self.path}:{self.line} {self.name}" if self.name else self.path
        return f"{where}: {self.summary}" if self.summary else where

    def is_called(self, name):
        short = self.name.rsplit(".", 1)[-1] if self.path.endswith(".py") else self.name
        return name in (self.name, short, f"{self.path}:{self.name}")


def shorten(text):
    text = " ".join((text or "").strip().split("\n\n")[0].split())
    return text if len(text) <= 120 else text[:117] + "..."


def python_pieces(path, source):
    tree, lines = ast.parse(source), source.splitlines()

    def start(node):
        return min([node.lineno, *(d.lineno for d in getattr(node, "decorator_list", []))])

    def piece(node, name, summary="", end=None):
        return Piece(path, start(node), name, shorten(summary), "\n".join(lines[start(node) - 1:end or node.end_lineno]))

    def inside(body, prefix=""):
        for node in body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                yield piece(node, prefix + node.name, ast.get_docstring(node))
            elif isinstance(node, ast.ClassDef):
                methods = [start(n) for n in node.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
                yield piece(node, prefix + node.name, ast.get_docstring(node), min(methods) - 1 if methods else None)
                yield from inside(node.body, prefix + node.name + ".")
            elif isinstance(node, (ast.Assign, ast.AnnAssign)):
                for target in node.targets if isinstance(node, ast.Assign) else [node.target]:
                    if isinstance(target, ast.Name) and (not prefix or target.id.isupper()):  # not the fields of a dataclass
                        yield piece(node, prefix + target.id)

    about = ast.get_docstring(tree) or ""
    return [Piece(path, 1, "", shorten(about), about), *inside(tree.body)]


def clips_pieces(path, source):
    lines, depth, begin = source.splitlines(), 0, 0

    def comment_above(line):
        """The first line of the comment that ends just above this line, or this line."""
        while line > 1 and lines[line - 2].startswith(";"):
            line -= 1
        return line

    about = re.match(r"(?:;.*\n?)*", source)[0]
    pieces = [Piece(path, 1, "", shorten(re.sub(r"(?m)^; ?", "", about)), about)]
    for token in re.finditer(r'"(?:\\.|[^"\\])*"|;.*|[()]', source):
        if token[0] == "(":
            if depth == 0:
                begin = token.start()
            depth += 1
        elif token[0] == ")":
            depth -= 1
            named = re.match(r"\(def\w+\s+([^\s()]+)", source[begin:])
            if depth == 0 and named:
                first, last = (source.count("\n", 0, at) + 1 for at in (begin, token.start()))
                top = comment_above(first)
                comment = " ".join(line.lstrip("; ") for line in lines[top - 1:first - 1])
                pieces.append(Piece(path, top, named[1], shorten(comment), "\n".join(lines[top - 1:last])))
    return pieces


def read_pieces(root):
    pieces = []
    for pattern in SOURCES:
        for file in sorted(root.glob(pattern)):
            read = python_pieces if file.suffix == ".py" else clips_pieces
            pieces += read(file.relative_to(root).as_posix(), file.read_text(encoding="utf-8"))
    return pieces


def read_rules(root):
    """The rules of Magic by number, each with its examples. None if the text isn't there."""
    file = root / RULES_TEXT
    if not file.exists():
        return None
    rules, number = {}, None
    for line in file.read_text(encoding="utf-8-sig").splitlines():
        if match := re.match(r"(\d{3}\.\d+[a-z]?)\.? ", line):
            number = match[1]
            rules[number] = line
        elif re.match(r"\d{1,3}\. |Glossary$", line):
            number = None
        elif number and line.strip():
            rules[number] += "\n" + line
    return rules


def magic_rule(number, pieces, rules):
    if rules is None:
        yield f"No rules text. Save it as {RULES_TEXT} to see rules here."
    else:
        yield from [text for n, text in rules.items() if n.rstrip("abcdefghijklmnopqrstuvwxyz") == number or n == number] or [
            f"There is no rule {number}."]
    end = r"(?![\da-z])" if number[-1].isalpha() else r"(?!\d)"
    named = re.compile(r"(?<![\d.])" + number.replace(".", "[._]") + end)  # tests are called test_702_103f_...
    if used := [str(p) for p in pieces if named.search(p.text)]:
        yield from ["Named in:", *used]


def search(words, pieces, rules):
    """The best matches: first those with every word, then those with any."""
    words = re.findall(r"[^\W_]+", words)
    if not words:
        return []
    table = sqlite3.connect(":memory:")
    table.execute("create virtual table found using fts5(shown unindexed, name, summary, text, tokenize = 'porter')")
    table.executemany("insert into found values (?, ?, ?, ?)", [
        *((str(p), p.name or p.path, p.summary, p.text) for p in pieces),
        *((f"rule {n}: {shorten(text.split(' ', 1)[1])}", "", "", text) for n, text in (rules or {}).items())])
    found = {}
    for joined in (" AND ", " OR "):
        query = joined.join(f'"{word}"' for word in words)
        found |= dict.fromkeys(shown for shown, in table.execute(
            "select shown from found where found match ? order by bm25(found, 0, 6, 3, 1) limit ?", (query, MOST_FOUND)))
    return list(found)[:MOST_FOUND]


def look_up(wanted, pieces, rules):
    """The lines to print for this argument, or none if nothing was found."""
    if re.fullmatch(r"\d{3}\.\d+[a-z]?", wanted):
        return list(magic_rule(wanted, pieces, rules))
    path = wanted.replace("\\", "/")
    if inside := [p for p in pieces if f"/{p.path}".endswith(f"/{path}")]:
        return [f"{p.path}: {p.summary}" if not p.name else f"  {str(p).split(':', 1)[1]}" for p in inside]
    named = [p for p in pieces if p.name and p.is_called(path)]
    if len(named) > MOST_SHOWN:
        return [f"{len(named)} are called {wanted}. Add the file for one of them, as in {named[0].path}:{named[0].name}", *map(str, named)]
    lines = []
    for p in named:
        lines += [f"== {p.path}:{p.line} {p.name}", p.text.rstrip()]
        lines += [str(m) for m in pieces if m.path == p.path and m.name.startswith(p.name + ".")]
    return lines or search(wanted, pieces, rules)


def main(args=None, root=ROOT):
    parser = argparse.ArgumentParser(prog="magic3.lookup", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("wanted", nargs="+")
    pieces, rules, missing = read_pieces(root), read_rules(root), False
    for wanted in parser.parse_args(args).wanted:
        lines = look_up(wanted, pieces, rules)
        missing |= not lines
        print("\n".join(lines or [f"Nothing found for {wanted!r}."]))
    return int(missing)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # card text has characters that a Windows console may not
    sys.exit(main())
