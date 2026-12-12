"""Parts A3/A4 — Finite automata models, determinization, and the scanner.

Data model (plain Python, no external deps):

  - An NFA is a set of states with transitions
        nfa.transitions[state][symbol] -> set of states
    symbol is a single character, or EPS (epsilon).
  - A DFA has a total transition function
        dfa.transitions[state][symbol] -> state
  - Accepting states of a tokenizer DFA are *labeled* with the token-class
    name they recognize (dfa.accepts[state] == "IDENT"), because one DFA
    serves the whole token specification.

The scanner performs MAXIMAL MUNCH (longest match wins) with PRIORITY
tie-breaking: among equally-long matches at the same position, the token
class declared earliest in the spec wins.
"""

from __future__ import annotations

from dataclasses import dataclass, field

EPS = ""  # epsilon-transition marker


class ScanError(ValueError):
    """Raised when no token class matches at the current input position.

    `position` is the 0-based character offset of the failure."""

    def __init__(self, message: str, position: int):
        super().__init__(message)
        self.position = position


@dataclass
class NFA:
    states: set[int] = field(default_factory=set)
    alphabet: set[str] = field(default_factory=set)  # excludes EPS
    transitions: dict[int, dict[str, set[int]]] = field(default_factory=dict)
    start: int = 0
    accepts: set[int] = field(default_factory=set)

    def simulate(self, s: str) -> bool:
        """True iff this NFA accepts string s (on-the-fly subset simulation
        with epsilon closures). Must handle epsilon cycles."""
        current = eps_closure(self, {self.start})
        for ch in s:
            nxt: set[int] = set()
            for state in current:
                nxt |= self.transitions.get(state, {}).get(ch, set())
            current = eps_closure(self, nxt)
        return bool(current & self.accepts)


@dataclass
class DFA:
    states: set[int] = field(default_factory=set)
    alphabet: set[str] = field(default_factory=set)
    transitions: dict[int, dict[str, int]] = field(default_factory=dict)
    start: int = 0
    # tokenizer DFAs label accepting states with token-class names:
    accepts: dict[int, str] = field(default_factory=dict)

    def simulate(self, s: str) -> str | None:
        """Return the accepting label for s, or None if rejected/incomplete."""
        state = self.start
        for ch in s:
            nxt = self.transitions.get(state, {}).get(ch)
            if nxt is None:
                return None
            state = nxt
        return self.accepts.get(state)


@dataclass
class Token:
    type: str
    lexeme: str
    position: int  # 0-based offset of the first character of the lexeme


def eps_closure(nfa: NFA, states: set[int]) -> set[int]:
    """Epsilon closure of a set of NFA states."""
    closure = set(states)
    stack = list(states)
    while stack:
        state = stack.pop()
        for nxt in nfa.transitions.get(state, {}).get(EPS, ()):
            if nxt not in closure:
                closure.add(nxt)
                stack.append(nxt)
    return closure


# Missing symbols (and the empty move) go to this sink. It is not accepting,
# and every alphabet symbol loops back to it, so the DFA transition function
# is total over nfa.alphabet.
_DEAD = -1


def _accept_label(subset: set[int] | frozenset[int], label_of: dict[int, str], priority: list[str]) -> str | None:
    """Highest-priority token label among NFA accepts inside subset."""
    rank = {name: index for index, name in enumerate(priority)}
    best: str | None = None
    best_rank: int | None = None
    for state in subset:
        name = label_of.get(state)
        if name is None:
            continue
        place = rank.get(name, len(priority))
        if best_rank is None or place < best_rank:
            best = name
            best_rank = place
    return best


def determinize(nfa: NFA, label_of: dict[int, str], priority: list[str]) -> DFA:
    """Subset construction (Sipser §1.2) producing a tokenizer DFA.

    label_of: NFA accept state -> token-class name.
    priority: token-class names from highest to lowest priority; when a
    DFA state contains several labeled NFA accept states, keep the label
    with the highest priority (this implements tie-breaking).
    Transitions must be total over `nfa.alphabet` (use a dead state -1 or
    omit transitions to it consistently and document your choice).
    """
    alphabet = set(nfa.alphabet)
    start_subset = frozenset(eps_closure(nfa, {nfa.start}))

    dfa = DFA(alphabet=set(alphabet))
    id_of: dict[frozenset[int], int] = {}

    def get_id(subset: frozenset[int]) -> int:
        sid = id_of.get(subset)
        if sid is None:
            sid = len(id_of)
            id_of[subset] = sid
            dfa.states.add(sid)
            dfa.transitions[sid] = {}
            label = _accept_label(subset, label_of, priority)
            if label is not None:
                dfa.accepts[sid] = label
        return sid

    dfa.start = get_id(start_subset)
    dfa.states.add(_DEAD)
    dfa.transitions[_DEAD] = {symbol: _DEAD for symbol in alphabet}

    queue = [start_subset]
    seen = {start_subset}
    while queue:
        subset = queue.pop()
        sid = id_of[subset]
        for symbol in alphabet:
            move: set[int] = set()
            for state in subset:
                move |= nfa.transitions.get(state, {}).get(symbol, set())
            closure = frozenset(eps_closure(nfa, move))
            if not closure:
                dfa.transitions[sid][symbol] = _DEAD
                continue
            nid = get_id(closure)
            dfa.transitions[sid][symbol] = nid
            if closure not in seen:
                seen.add(closure)
                queue.append(closure)
    return dfa


def build_token_dfa(spec: "TokenSpec") -> DFA:
    """Compile every token class of the spec into one combined DFA.

    Steps: compile each class regex to an NFA (regex_compiler), union the
    NFAs with a new start state and epsilon edges, then determinize with
    per-class labels and spec-order priority.
    """
    from .regex_compiler import compile_regex

    combined = NFA()
    combined.start = 0
    combined.states.add(0)
    combined.transitions[0] = {}
    next_id = 1
    label_of: dict[int, str] = {}

    for token in spec.tokens:
        part = compile_regex(token.regex)
        mapping = {old: next_id + offset for offset, old in enumerate(sorted(part.states))}
        next_id += len(mapping)
        for new in mapping.values():
            combined.states.add(new)
            combined.transitions[new] = {}
        for old, trans in part.transitions.items():
            new = mapping[old]
            for symbol, dests in trans.items():
                combined.transitions[new][symbol] = {mapping[dest] for dest in dests}
                if symbol != EPS:
                    combined.alphabet.add(symbol)
        combined.transitions[0].setdefault(EPS, set()).add(mapping[part.start])
        for accept in part.accepts:
            mapped = mapping[accept]
            combined.accepts.add(mapped)
            label_of[mapped] = token.name

    return determinize(combined, label_of, list(spec.names))


def scan(dfa: DFA, spec: "TokenSpec", text: str) -> list[Token]:
    """Tokenize `text` by repeated maximal munch from the DFA start state.

    At each position: walk the DFA as far as possible, remember the last
    accepting label seen and its length; emit that Token (longest match);
    if the class has skip=true, discard instead. On no match, raise
    ScanError with the failing position. Must handle end-of-input while
    inside a token (e.g. text ending in an identifier).
    """
    skip_types = {token.name for token in spec.tokens if token.skip}
    tokens: list[Token] = []
    pos = 0
    n = len(text)

    while pos < n:
        state = dfa.start
        last_label = None
        last_len = 0
        i = pos
        while i < n:
            moves = dfa.transitions.get(state)
            if not moves or text[i] not in moves:
                break
            state = moves[text[i]]
            # A move into the sink does not consume the character.
            if state is None or state == _DEAD:
                break
            i += 1
            if state in dfa.accepts:
                last_label = dfa.accepts[state]
                last_len = i - pos

        if last_label is None:
            raise ScanError(f"no token at position {pos}", pos)

        if last_label not in skip_types:
            tokens.append(Token(type=last_label, lexeme=text[pos:pos + last_len], position=pos))
        pos += last_len

    return tokens
