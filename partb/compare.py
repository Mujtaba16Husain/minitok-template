"""Part B: compare the minitok tokenizer with OpenAI's tiktoken (cl100k_base).

Run from the repository root:
    python partb/compare.py

The results are printed and also saved to partb/results.txt for the report.
tiktoken is used ONLY in this script (Part B), never inside minitok/.
"""
import sys
from collections import Counter
from pathlib import Path

import tiktoken

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))  # so "import minitok" works

from minitok.spec import load_spec  # noqa: E402
from minitok.automata import ScanError, build_token_dfa, scan  # noqa: E402

CORPUS = HERE / "corpus.txt"
SPEC = HERE / "tokens.json"
RESULTS = HERE / "results.txt"

# words the report has to discuss: numbers, a long identifier, a rare word, emoji
SPECIAL_CASES = [
    "3.14159",
    "1000000",
    "42",
    "maximal_munch_scanner_state",
    "antidisestablishmentarianism",
    "😀",
    "🚀",
    "🎉",
]


def minitok_tokens(dfa, spec, text):
    """Scan text with minitok. The scanner stops at the first character no
    token class matches (e.g. an emoji); here we record that character as
    UNKNOWN and continue, so the whole corpus can be counted."""
    tokens = []  # list of (type, lexeme)
    pos = 0
    while pos < len(text):
        rest = text[pos:]
        try:
            tokens += [(t.type, t.lexeme) for t in scan(dfa, spec, rest)]
            break
        except ScanError as e:
            bad = e.position
            if bad > 0:
                tokens += [(t.type, t.lexeme) for t in scan(dfa, spec, rest[:bad])]
            tokens.append(("UNKNOWN", rest[bad]))
            pos += bad + 1
    return tokens


def show(piece):
    """Show one tiktoken token. A token can be only part of a UTF-8
    character (emoji are often split), so fall back to raw bytes."""
    try:
        return repr(piece.decode("utf-8"))
    except UnicodeDecodeError:
        return repr(piece)


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except AttributeError:
        pass

    lines = []

    def out(s=""):
        print(s)
        lines.append(s)

    text = CORPUS.read_text(encoding="utf-8")
    out(f"Corpus: {len(text.encode('utf-8'))} bytes, {len(text)} characters")
    out()

    # ---- tiktoken -------------------------------------------------------
    enc = tiktoken.get_encoding("cl100k_base")
    ids = enc.encode(text)
    out("== tiktoken (cl100k_base, BPE) ==")
    out(f"vocabulary size:      {enc.n_vocab}")
    out(f"tokens in corpus:     {len(ids)}")
    out(f"distinct tokens used: {len(set(ids))}")
    out()

    # ---- minitok --------------------------------------------------------
    spec = load_spec(SPEC)
    out("== minitok (regex -> DFA, maximal munch) ==")
    out(f"token classes in spec: {len(spec.tokens)} ({', '.join(spec.names)})")
    try:
        dfa = build_token_dfa(spec)
        mt = minitok_tokens(dfa, spec, text)
    except NotImplementedError as e:
        dfa = None
        out(f"minitok tokenizer NOT AVAILABLE yet: {e}")
    else:
        per_class = Counter(kind for kind, _ in mt)
        out(f"tokens in corpus:      {len(mt)}")
        out(f"distinct lexemes:      {len(set(lex for _, lex in mt))}")
        out("tokens per class:      "
            + ", ".join(f"{k}={v}" for k, v in per_class.most_common()))
    out()

    # ---- special cases --------------------------------------------------
    out("== special cases ==")
    for word in SPECIAL_CASES:
        pieces = [show(enc.decode_single_token_bytes(t)) for t in enc.encode(word)]
        out(f"{word}")
        out(f"    tiktoken: {len(pieces)} token(s): {', '.join(pieces)}")
        if dfa is not None:
            m = minitok_tokens(dfa, spec, word)
            out(f"    minitok:  {len(m)} token(s): {m}")
    out()

    RESULTS.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"(saved to {RESULTS.relative_to(HERE.parent)})")


if __name__ == "__main__":
    main()