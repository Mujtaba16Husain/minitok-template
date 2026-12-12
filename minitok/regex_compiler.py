"""Part A2 — Regular-expression compiler: regex -> NFA (Thompson's construction).

Grammar you must support (see spec.py for the surface syntax):

    union   := concat ('|' concat)*
    concat  := star+
    star    := atom '*'*
    atom    := LITERAL | CLASS | '(' union ')'
    CLASS   := '<letter>' | '<digit>'
    LITERAL := alnum | escaped operator char | space | '_' | '.' etc.

Design guidance:
  - Parse to an AST (or postfix) with correct precedence (* > concat > |).
  - Compile each AST node to an NFA fragment following Sipser's inductive
    construction (§1.3): one start state, one accept state per fragment.
  - Remember: postfix '*' in THIS spec means "one or more" (a+), so
    `a*` compiles as concat(a, closure(a)). Empty matches must be impossible.
"""

from __future__ import annotations

from dataclasses import dataclass

from .automata import EPS, NFA


class RegexSyntaxError(ValueError):
    """Raised for malformed regular expressions."""


@dataclass
class _Node:
    """Suggested AST node. You may use your own representation."""

    kind: str  # 'literal' | 'class' | 'union' | 'concat' | 'plus'
    value: str = ""
    children: list["_Node"] | None = None


_LETTERS = frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ")
_DIGITS = frozenset("0123456789")
_CLASSES = {"letter": _LETTERS, "digit": _DIGITS}


class _Parser:
    def __init__(self, regex: str):
        self.s = regex
        self.n = len(regex)
        self.i = 0

    def peek(self) -> str | None:
        return self.s[self.i] if self.i < self.n else None

    def union(self) -> _Node:
        node = self.concat()
        parts = [node]
        while self.peek() == "|":
            self.i += 1
            if self.peek() is None or self.peek() in ")|":
                raise RegexSyntaxError("dangling '|'")
            parts.append(self.concat())
        if len(parts) == 1:
            return parts[0]
        return _Node("union", children=parts)

    def concat(self) -> _Node:
        if self.peek() is None or self.peek() in ")|":
            raise RegexSyntaxError("expected an atom")
        parts = [self.star()]
        while self.peek() is not None and self.peek() not in ")|":
            parts.append(self.star())
        if len(parts) == 1:
            return parts[0]
        return _Node("concat", children=parts)

    def star(self) -> _Node:
        node = self.atom()
        while self.peek() == "*":
            self.i += 1
            # In this spec '*' is one-or-more, not Kleene star.
            node = _Node("plus", children=[node])
        return node

    def atom(self) -> _Node:
        c = self.peek()
        if c is None:
            raise RegexSyntaxError("unexpected end of regex")
        if c == "(":
            self.i += 1
            if self.peek() == ")":
                raise RegexSyntaxError("empty group")
            node = self.union()
            if self.peek() != ")":
                raise RegexSyntaxError("unbalanced parentheses")
            self.i += 1
            return node
        if c == ")":
            raise RegexSyntaxError("unbalanced parentheses")
        if c == "|":
            raise RegexSyntaxError("dangling '|'")
        if c == "*":
            raise RegexSyntaxError("'*' has nothing to repeat")
        if c == "\\":
            self.i += 1
            if self.i >= self.n:
                raise RegexSyntaxError("regex ends with a lone backslash")
            ch = self.s[self.i]
            self.i += 1
            return _Node("literal", value=ch)
        if c == "<":
            cls = self._class_name()
            if cls is not None:
                return _Node("class", value=cls)
            self.i += 1
            return _Node("literal", value="<")
        self.i += 1
        return _Node("literal", value=c)

    def _class_name(self) -> str | None:
        """If the upcoming text is <letters>, consume it and return the name."""
        j = self.i + 1
        while j < self.n and self.s[j].isalpha():
            j += 1
        if j > self.i + 1 and j < self.n and self.s[j] == ">":
            name = self.s[self.i + 1 : j]
            if name not in _CLASSES:
                raise RegexSyntaxError(f"unknown shorthand class <{name}>")
            self.i = j + 1
            return name
        return None


def parse(regex: str) -> _Node:
    """Parse a regex string into an AST. Raise RegexSyntaxError on bad input."""
    if regex == "":
        raise RegexSyntaxError("empty regex")
    parser = _Parser(regex)
    node = parser.union()
    if parser.i != parser.n:
        if parser.peek() == ")":
            raise RegexSyntaxError("unbalanced parentheses")
        raise RegexSyntaxError(f"unexpected character {parser.peek()!r}")
    return node


class _Builder:
    def __init__(self) -> None:
        self.nfa = NFA()
        self._next = 0

    def fresh(self) -> int:
        state = self._next
        self._next += 1
        self.nfa.states.add(state)
        self.nfa.transitions[state] = {}
        return state

    def edge(self, src: int, symbol: str, dst: int) -> None:
        self.nfa.transitions[src].setdefault(symbol, set()).add(dst)
        if symbol != EPS:
            self.nfa.alphabet.add(symbol)

    def compile(self, node: _Node) -> tuple[int, int]:
        if node.kind == "literal":
            start, accept = self.fresh(), self.fresh()
            self.edge(start, node.value, accept)
            return start, accept
        if node.kind == "class":
            start, accept = self.fresh(), self.fresh()
            for ch in _CLASSES[node.value]:
                self.edge(start, ch, accept)
            return start, accept
        if node.kind == "concat":
            children = node.children or []
            start, accept = self.compile(children[0])
            for child in children[1:]:
                child_start, child_accept = self.compile(child)
                self.edge(accept, EPS, child_start)
                accept = child_accept
            return start, accept
        if node.kind == "union":
            start, accept = self.fresh(), self.fresh()
            for child in node.children or []:
                child_start, child_accept = self.compile(child)
                self.edge(start, EPS, child_start)
                self.edge(child_accept, EPS, accept)
            return start, accept
        if node.kind == "plus":
            # One or more: enter the body, loop back, and only then accept.
            body_start, body_accept = self.compile((node.children or [node])[0])
            start, accept = self.fresh(), self.fresh()
            self.edge(start, EPS, body_start)
            self.edge(body_accept, EPS, body_start)
            self.edge(body_accept, EPS, accept)
            return start, accept
        raise RegexSyntaxError(f"unknown regex node {node.kind!r}")


def compile_regex(regex: str) -> NFA:
    """Compile a regex string to an NFA (see automata.NFA for the model).

    The returned NFA must accept exactly the (non-empty) language of the
    regex, have exactly one start state and one accept state, and use
    epsilon transitions as needed (automata.EPS).
    """
    builder = _Builder()
    start, accept = builder.compile(parse(regex))
    builder.nfa.start = start
    builder.nfa.accepts = {accept}
    return builder.nfa
