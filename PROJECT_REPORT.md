# minitok Project Report

**Course:** ITCS317 — Formal Languages and Automata
**Project:** minitok: Regular Languages Meet LLMs
**Weight:** 5% of the course grade
**Work mode:** pair, one shared repository

## Team

| Name | Student ID | GitHub |
|---|---|---|
| Mujtaba Anwar Hasan Husain | 202302746 | @Mujtaba16Husain |
| Hasan jawad ali  Abbas | 20220 | @hasanjami |

Repository: `Mujtaba16Husain/minitok-template`.

## What the project is

Large language models do not read raw characters. Before the network runs, a tokenizer cuts the text into tokens. The classical core of that step is exactly Chapter 1 of this course: a regular expression compiled to a finite automaton, then a scanner that keeps the longest match.

In this project we build that core ourselves in Python, using only the standard library. We then compare it with OpenAI's production tokenizer, `tiktoken` with the `cl100k_base` encoding, which is byte-pair encoding rather than a regular expression we wrote by hand.

The path from a specification file to a token stream is:

1. A JSON file lists token classes in order. That order is priority.
2. Each regular expression is compiled to an NFA by Thompson's construction.
3. The NFAs are joined under one new start state and turned into a single DFA.
4. The scanner walks the text by longest match and drops classes marked `skip` (whitespace, for example).

## The parts

### A1 — Token specification (`minitok/spec.py`, 10 pts)

`load_spec` reads the JSON and checks that:

- the file is valid JSON and contains a non-empty `tokens` list
- names are not duplicated
- no regex is empty, and parentheses are balanced
- the only shorthand classes are `<letter>` and `<digit>`
- the regex cannot match the empty string, because a token must be non-empty

Any violation raises `SpecError` with a message that says what is wrong. The declared order is preserved, because the earlier class wins a tie.

A later fix handles a practical JSON problem. Patterns such as `\+` are not legal JSON escapes. The loader retries and keeps that backslash as a literal, so a valid token spec is not rejected before it ever reaches the automaton.

### A2 — Regex to NFA (`minitok/regex_compiler.py`, 20 pts)

The dialect we support:

| Form | Meaning |
|---|---|
| `a`, `3`, `.`, `_` | a literal character |
| `\*`, `\+`, `\|` | the operator character itself, as a literal |
| `<letter>` | `a–z` and `A–Z` |
| `<digit>` | `0–9` |
| `a\|b` | union |
| `ab` | concatenation |
| `(...)` | grouping |
| `a*` | one or more, not zero or more |

Precedence is `*` over concatenation over `|`.

In this project `*` is the plus operation `a+`, not Kleene star. A token is not allowed to be empty. So `a*` accepts `a` and `aaa` and rejects the empty string, and `<digit>*` accepts `42` and rejects ε.

Compilation is two steps. The regex is parsed into a tree, then each node becomes an NFA fragment by Thompson's construction (Sipser §1.3). Every fragment has one start state and one accept state, and ε-transitions join the fragments. Simulation follows ε-closure and still terminates when ε-edges form a cycle.

Broken input (unbalanced parentheses, a dangling `|`, an empty pattern) raises `RegexSyntaxError`.

### A3 — NFA to DFA (`minitok/automata.py`, 20 pts)

`eps_closure` collects every state reachable by ε-transitions, including cycles.

`determinize` is the subset construction (Sipser §1.2). Each DFA state is a set of NFA states. If that set contains more than one accepting token class, we keep the highest-priority name, meaning the one that appears earlier in the spec.

`build_token_dfa` compiles every class to an NFA, links them from a fresh start state by ε-edges, and determinizes once. An accepting DFA state is labeled with the class name, such as `IDENT` or `FLOAT`.

That is why the course examples behave as they do:

- `hello_9` ends in `IDENT`
- `42` ends in `INT`
- `3.14` ends in `FLOAT`, while `3.` is not a float, because the `<digit>*` after the dot still needs at least one digit
- `==` ends in `OP`

Moves that have no transition on a symbol of the alphabet go to a dead state, `-1`, so the transition function stays total.

### A4 — Scanner and command line (`scan` and `python -m minitok`, 20 pts)

From each position in the text, `scan`:

- runs the DFA from its start state as far as it can
- remembers the last accepted label and the last length
- emits `(type, lexeme, position)`
- discards the token when the class has `skip` set
- raises `ScanError` with that position when nothing was accepted

This is maximal munch: the longest match wins. So `==` is one operator, not two `=` signs, and `3.14` is a float, not an integer followed by a dot.

The command line lives in `minitok/__main__.py`:

```text
python -m minitok tokenize SPEC INPUT
```

Each token is one line: `TYPE`, a tab, the lexeme, a tab, and the position. On failure the program prints `error: no token at position N` and exits with status 1.

### Part B — Comparison with tiktoken (30 pts, graded by hand)

Under `partb/` we use a corpus longer than 2 KB (the saved file is 2294 bytes) mixing code and prose. `partb/compare.py` is the only place `tiktoken` is allowed.

The minitok spec for this part has six classes: whitespace, float, int, identifier, operator, and punctuation. The identifier pattern also accepts a single letter, written as `(<letter>|_)` or that letter followed by the rest of the name. That split matters because `*` means one or more. A pattern written only as `<letter>(...)*` would reject the name `x`.

The tiktoken numbers saved in `partb/results.txt` for this corpus are:

- `cl100k_base` vocabulary size: 100277
- tokens on the corpus: 536
- distinct tokens used: 252

How a finite automaton and BPE treat the same strings:

| Text | tiktoken |
|---|---|
| `3.14159` | `3`, `.`, `141`, `59` |
| `1000000` | `100`, `000`, `0` |
| `42` | one token |
| `maximal_munch_scanner_state` | seven pieces, including `max`, `imal`, and `_sc` |
| `antidisestablishmentarianism` | six pieces, including `establish` and `arian` |
| emoji | split into UTF-8 bytes, not kept as one "word" |

When the scanner is running, minitok emits lexer-level tokens: a long identifier stays one token, and a float stays one `FLOAT`. Emoji matches no class, so the scanner stops. tiktoken does not stop. It learned short pieces from data, so a rare word, a long number, and an emoji are all broken apart.

Both are finite-state in flavor. BPE reads left to right and applies a stored list of merges. A regular expression becomes a real DFA. The difference is that minitok is an automaton we can draw and whose language we can prove. BPE is a learned vocabulary, not a regular expression we wrote.

The bonus (`train_bpe`, `encode`, and `decode` in `bpe_from_scratch.py`) is not implemented. The extra 2% requires every bonus test to pass and a section in `report.pdf`. Partial credit is not given.

## What each of us did

The split below comes from the Git history of the repository, not from the table in `CONTRIBUTIONS.md`. That table currently lists both members as having done every part, each at 100%, so the shares add up to 200%. It should be corrected before submission so the total is 100% and the text matches the commits.

### Mujtaba Anwar Hasan Husain

- Filled in the contribution sheet and the team names.
- Wrote A1: `load_spec` and the validation in `minitok/spec.py`.
- Fixed JSON loading so regex backslashes such as `\+` are accepted.
- Prepared Part B: the corpus `partb/corpus.txt`, the spec `partb/tokens.json`, and the comparison script `partb/compare.py`. He ran the tiktoken comparison and saved `partb/results.txt`.
- Documented the tools we used in `README.md`.
- Restored `tests/` and `grading/` to the original template after those files had been changed. They are locked by a SHA-256 checksum, and editing them fails autograding.

### Hasan Abbas

- Wrote A2: the parser and Thompson construction in `minitok/regex_compiler.py`, together with NFA simulation and ε-closure.
- Wrote A3: `eps_closure`, `determinize`, and `build_token_dfa` in `minitok/automata.py`, including priority when several labels land in one DFA state.
- Added A4: the `scan` function (longest match) in the same automata module. The command-line entry point was already in the template and calls this function.

The A2/A3 commit is under the account `hasabbas`. The other commits are under `Mujtaba16Husain`. The course asks both members to appear in the history with their own accounts, and both do.

## What we learned

1. **A regular expression is not a search box.** It describes a language, and turning it into a machine is a sequence we can justify: a tree, then an NFA, then a DFA.

2. **Star in this project is not Kleene star.** `*` means one or more, so a token cannot be empty. That small choice changes identifiers. `<letter>(<letter>|<digit>|_)*` does not accept the single letter `x`, which is why the Part B spec separates the one-character case from the longer tail.

3. **Epsilon is not a detail.** ε-closure is what makes concatenation and union work, and it has to stop when an ε-edge loops back. Without that, simulation never finishes.

4. **One DFA is enough for every class.** We do not build a separate machine per class and then pick a winner. The machines are unioned first, and the accept state carries the name. When two names sit in the same state, file order decides.

5. **Longest match is not the same as priority.** While scanning, `3.14` passes through an integer state and then continues into a float. The longer match wins. Priority is used only when the lengths are equal.

6. **A JSON escape is not a regex escape.** In JSON, `\t` is a real tab. `\+` is not a legal JSON escape, even though the regex needs that backslash. Getting this wrong rejects the spec before the automaton is ever built.

7. **The tests are part of the specification, and the template is locked.** Changing `tests/` or `grading/` breaks the checksum and counts as misconduct. A failing test is fixed in `minitok/`, not in the test file. A few tests in the original release disagree with the meaning of `*` (they expect `(a|bb)*c` to accept `c`, or they expect `x` to be an identifier even though the pattern demands an extra character). A later template update fixes those cases. Our repository put the test files back to the first published copies.

8. **An LLM tokenizer is not a DFA we wrote.** BPE splits a rare word, a number, and an emoji into common pieces because its vocabulary was learned from data. Our machine rejects emoji because no class describes them, and it keeps a long identifier as one token because the regex said so. Both read left to right. Only one of them is a finite automaton in the sense of Chapter 1.

## Still open before submission

- `CONTRIBUTIONS.md` should be edited so the shares add up to 100% and the descriptions match the history above.
- The Part B `report.pdf` (one to two pages) is not in the repo yet. The tiktoken figures are in `partb/results.txt`, but the minitok line in that file is stale: it was written before `build_token_dfa` existed. Running `python partb/compare.py` again, with `tiktoken` installed, refreshes the comparison.
- The BPE bonus is not implemented.
- The original A2 test `test_nested` still expects `(a|bb)*c` to accept `c`. Our compiler rejects `c`, because `*` means one or more. The A4 tests that use a one-letter identifier (`x`) fail on the original test spec for the same reason.
