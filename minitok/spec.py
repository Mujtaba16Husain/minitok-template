r"""Part A1 — Token specification loader and validator.

A token specification is a JSON object:

{
  "tokens": [
    {"name": "WS",    "regex": "( |\t|\n)*",        "skip": true},
    {"name": "FLOAT", "regex": "<digit>*.<digit>*", "skip": false},
    {"name": "INT",   "regex": "<digit>*",          "skip": false},
    {"name": "IDENT", "regex": "<letter>(<letter>|<digit>|_)*", "skip": false},
    {"name": "OP",    "regex": "==|=|\+|-|\*|/|<|>", "skip": false}
  ]
}

Regex syntax (a small extension of Sipser §1.3):
  literals          letters, digits, and the operator characters + - * / < > =
                    when they are NOT acting as operators (use \\ to escape
                    operator chars: \\* means literal asterisk)
  <letter>          shorthand class: a-z A-Z
  <digit>           shorthand class: 0-9
  a|b               union
  ab                concatenation
  a*                Kleene star (in this spec: ONE or more repetitions, i.e.
                    the regular operation a(a)*  — "plus" — because a token
                    must be non-empty; see README §A2)
  ( ... )           grouping
  Precedence: * > concatenation > |

`skip: true` token classes (typically whitespace/comments) are recognized
and discarded by the scanner instead of being emitted.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path


class SpecError(ValueError):
    """Raised when a token specification is invalid."""


@dataclass
class TokenClass:
    name: str
    regex: str
    skip: bool = False


@dataclass
class TokenSpec:
    tokens: list[TokenClass] = field(default_factory=list)

    @property
    def names(self) -> list[str]:
        return [t.name for t in self.tokens]

_KNOWN_CLASSES = {"letter", "digit"}


def _read_json(source):
    """Return the parsed JSON from a file path or a JSON string."""
    if isinstance(source, str) and source.strip().startswith(("{", "[")):
        text = source
    else:
        path = Path(source)
        try:
            exists = path.is_file()
        except OSError:
            exists = False
        if not exists:
            raise SpecError(f"spec file not found: {source}")
        text = path.read_text(encoding="utf-8")
    
    try:
        return json.loads(text)
    except json.JSONDecodeError as e:
        first_error = e
    # Regexes often contain backslashes like \+ that are not valid JSON
    # escapes. Keep such a backslash as a literal backslash and try again.
    try:
        return json.loads(_keep_regex_backslashes(text))
    except json.JSONDecodeError:
        raise SpecError(f"malformed JSON: {first_error}") from first_error


_JSON_ESCAPES = set('"\\/bfnrtu')


def _keep_regex_backslashes(text):
    """Double every backslash that does not start a valid JSON escape."""
    out = []
    i = 0
    while i < len(text):
        c = text[i]
        if c == "\\" and i + 1 < len(text):
            nxt = text[i + 1]
            if nxt in _JSON_ESCAPES:
                out.append(c + nxt)   # valid JSON escape: keep as is
            else:
                out.append("\\\\" + nxt)  # e.g. \+ -> \\+
            i += 2
            continue
        out.append(c)
        i += 1
    return "".join(out)


def _get_token_list(data):
    """Check that data is an object with a non-empty "tokens" list."""
    if not isinstance(data, dict):
        raise SpecError("spec must be a JSON object")
    if "tokens" not in data:
        raise SpecError('spec is missing the "tokens" list')
    entries = data["tokens"]
    if not isinstance(entries, list):
        raise SpecError('"tokens" must be a list')
    if not entries:
        raise SpecError('"tokens" list is empty')
    return entries


def _make_token(index, entry):
    """Build a TokenClass from one entry of the "tokens" list."""
    if not isinstance(entry, dict):
        raise SpecError(f"token #{index} must be a JSON object")
    name = entry.get("name")
    if not isinstance(name, str) or not name:
        raise SpecError(f"token #{index} needs a non-empty string \"name\"")
    regex = entry.get("regex")
    if not isinstance(regex, str):
        raise SpecError(f"token {name!r}: \"regex\" must be a string")
    skip = entry.get("skip", False)
    if not isinstance(skip, bool):
        raise SpecError(f"token {name!r}: \"skip\" must be true or false")
    return TokenClass(name=name, regex=regex, skip=skip)


def _check_regex(name, regex):
    """Reject empty regexes, unbalanced parentheses, unknown shorthand
    classes, and regexes that could match the empty string."""
    if regex == "":
        raise SpecError(f"token {name!r}: regex is empty")

    depth = 0      # how many "(" are still open
    prev = None    # what came last: None (start), "(", "|", or "atom"
    i = 0
    n = len(regex)
    while i < n:
        c = regex[i]

        if c == "\\":                      # escaped char = literal
            if i + 1 >= n:
                raise SpecError(f"token {name!r}: regex ends with a lone backslash")
            prev = "atom"
            i += 2
            continue

        if c == "<":                       # maybe a shorthand like <digit>
            j = i + 1
            while j < n and regex[j].isalpha():
                j += 1
            if j > i + 1 and j < n and regex[j] == ">":
                cls = regex[i + 1:j]
                if cls not in _KNOWN_CLASSES:
                    raise SpecError(f"token {name!r}: unknown shorthand class <{cls}>")
                prev = "atom"
                i = j + 1
                continue
            prev = "atom"                  # otherwise '<' is a literal
            i += 1
            continue

        if c == "(":
            depth += 1
            prev = "("
        elif c == ")":
            depth -= 1
            if depth < 0:
                raise SpecError(f"token {name!r}: unbalanced parentheses (extra ')')")
            if prev in ("(", "|"):
                raise SpecError(f"token {name!r}: empty group or alternative can match the empty string")
            prev = "atom"
        elif c == "|":
            if prev in (None, "(", "|"):
                raise SpecError(f"token {name!r}: empty alternative can match the empty string")
            prev = "|"
        elif c == "*":
            pass                           # '*' does not change prev
        else:
            prev = "atom"
        i += 1

    if depth != 0:
        raise SpecError(f"token {name!r}: unbalanced parentheses (missing ')')")
    if prev == "|":
        raise SpecError(f"token {name!r}: empty alternative can match the empty string")

def load_spec(source: str | Path) -> TokenSpec:
    """Load and validate a token specification from a JSON file path or a
    JSON string.

    Must raise SpecError (with a helpful message) for:
      - malformed JSON
      - missing/empty "tokens" list
      - duplicate token names
      - empty regex strings
      - regexes that can match the empty string (tokens must be non-empty)
      - unknown shorthand classes or unbalanced parentheses

    Returns a TokenSpec preserving the declared order (order defines
    priority for maximal-munch tie-breaking: earlier = higher priority).
    """
    data = _read_json(source)
    entries = _get_token_list(data)
    tokens = []
    seen = set()
    for index, entry in enumerate(entries):
        tok = _make_token(index, entry)
        if tok.name in seen:
            raise SpecError(f"duplicate token name: {tok.name!r}")
        seen.add(tok.name)
        _check_regex(tok.name, tok.regex)
        tokens.append(tok)
    return TokenSpec(tokens=tokens)