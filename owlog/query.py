"""Deterministic query normalization for FTS5.

User text is data. Every token is quoted before it is placed in a MATCH
expression. This is not a Turkish stemmer and it does not fold ASCII i
into dotless ı.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from owlog.errors import Exit, OwlogError
from owlog.index import analyze_terms

# Function words only. Technical words, negations, and numbers are not listed.
_STOP = frozenset(
    {
        "a",
        "an",
        "the",
        "is",
        "are",
        "was",
        "were",
        "be",
        "been",
        "being",
        "am",
        "of",
        "to",
        "in",
        "on",
        "for",
        "and",
        "or",
        "but",
        "with",
        "by",
        "from",
        "at",
        "as",
        "into",
        "over",
        "after",
        "before",
        "between",
        "about",
        "against",
        "during",
        "without",
        "within",
        "through",
        "than",
        "then",
        "so",
        "if",
        "because",
        "while",
        "where",
        "when",
        "what",
        "which",
        "who",
        "whom",
        "whose",
        "why",
        "how",
        "this",
        "that",
        "these",
        "those",
        "it",
        "its",
        "it's",
        "i",
        "you",
        "he",
        "she",
        "we",
        "they",
        "them",
        "their",
        "my",
        "your",
        "our",
        "his",
        "her",
        "do",
        "does",
        "did",
        "doing",
        "done",
        "have",
        "has",
        "had",
        "having",
        "will",
        "would",
        "shall",
        "should",
        "can",
        "could",
        "may",
        "might",
        "must",
        "ve",
        "veya",
        "ile",
        "icin",
        "için",
        "bir",
        "bu",
        "su",
        "şu",
        "da",
        "de",
        "den",
        "dan",
        "mi",
        "mı",
        "mu",
        "mü",
        "midir",
        "mıdır",
        "mudur",
        "ne",
        "nasil",
        "nasıl",
        "neden",
        "nicin",
        "niçin",
        "nedir",
        "nelerdir",
        "hangi",
        "olan",
        "olarak",
        "gibi",
        "kadar",
        "diye",
        "yani",
        "ama",
        "fakat",
        "ancak",
        "hem",
        "ya",
        "daha",
        "cok",
        "çok",
        "en",
        "her",
        "ki",
        "ise",
        "sonra",
        "once",
        "önce",
        "gore",
        "göre",
        "uzere",
        "üzere",
        "uzerine",
        "üzerine",
        "hakkinda",
        "hakkında",
        "ilgili",
        "bunlar",
        "sunlar",
        "şunlar",
    }
)

# Removed only when every part of the frame is present, so a lone "gelir" still searches.
_FRAMES = (
    ("anlama", "gelir"),
    ("anlamına", "gelir"),
    ("anlamina", "gelir"),
)

_TOKEN = re.compile(
    r"\d+(?:\.\d+)+"
    r"|[^\W\d_](?:[^\W_]|[\d_+\-#.])*"
    r"|\d+",
    re.UNICODE,
)

_TR_LETTERS = frozenset("çğıöşüıÇĞİÖŞÜ")
_I_SWAP = str.maketrans({"i": "ı", "ı": "i", "İ": "I", "I": "ı"})

# Common workflow verbs. Expansion is only tried after normal lexical recall,
# and every query term still needs evidence in the same note.
_EQUIVALENTS = (
    ("start", "begin", "launch"),
    ("stop", "halt"),
    ("enable", "activate"),
    ("disable", "deactivate"),
    ("verify", "validate"),
    ("remove", "delete"),
    ("retain", "preserve"),
    ("store", "save", "persist"),
    ("restrict", "limit"),
)
_ALIASES = {word: tuple(other for other in group if other != word) for group in _EQUIVALENTS for word in group}
# Narrow English derivational word-form families not unified by SQLite's Porter stemmer.
_MORPH_FAMILIES = (
    ("sign", "signing", "signed", "signer", "signature", "signatures"),
)
_MORPH_FORMS = {
    word: ("sign", "signer", "signature")
    for group in _MORPH_FAMILIES
    for word in group
}
_TR_SUFFIXES = tuple(sorted(
    ("larımız", "lerimiz", "larımızın", "lerimizin", "larınız", "leriniz", "ların", "lerin",
     "ları", "leri", "lar", "ler", "ımız", "imiz", "umuz", "ümüz", "mız", "miz", "muz", "müz", "dan", "den", "daki",
     "deki", "dır", "dir", "sı", "si", "su", "sü", "ın", "in", "un", "ün", "ı", "i", "u", "ü"),
    key=len, reverse=True,
))


@dataclass(frozen=True)
class ParsedQuery:
    tokens: tuple[str, ...]
    expand_i: bool


def fold_key(token: str) -> str:
    return unicodedata.normalize("NFKC", token).casefold().replace("\u0307", "")


def parse_query(text: str) -> ParsedQuery:
    """Content tokens in order. Raises USAGE when nothing searchable remains."""
    normalized = unicodedata.normalize("NFKC", text).replace("\u0307", "")
    raw = [match.group(0) for match in _TOKEN.finditer(normalized)]
    kept: list[str] = []
    seen: set[str] = set()
    for token in raw:
        key = fold_key(token)
        if key in seen:
            continue
        if any(ch.isdigit() for ch in token):
            kept.append(token)
            seen.add(key)
            continue
        if key in _STOP:
            continue
        if len(key) < 2 and "+" not in token and "#" not in token:
            continue
        kept.append(token)
        seen.add(key)
    kept = _strip_frames(kept)
    if not kept:
        raise OwlogError(Exit.USAGE, "Query has no searchable token.")
    expand = any(ch in _TR_LETTERS for ch in normalized)
    return ParsedQuery(tuple(kept), expand)


def and_expr(tokens: tuple[str, ...] | list[str], *, expand_i: bool) -> str:
    return " AND ".join(_clause(token, expand_i=expand_i) for token in tokens)


def or_expr(tokens: tuple[str, ...] | list[str], *, expand_i: bool) -> str:
    return " OR ".join(_clause(token, expand_i=expand_i) for token in tokens)


def phrase_expr(tokens: tuple[str, ...] | list[str]) -> str:
    inner = " ".join(token.replace('"', '""') for token in tokens)
    return f'"{inner}"'


def _is_alpha_hyphen_compound(word: str) -> bool:
    """Return True for natural-language alphabetic hyphenated compounds like dead-letter."""
    if "-" not in word:
        return False
    parts = word.split("-")
    return len(parts) >= 2 and all(part.isalpha() for part in parts)


def token_options(token: str, *, expand_i: bool) -> list[set[str]]:
    """FTS term sets that satisfy this one query token."""
    options: list[set[str]] = [set(analyze_terms(token))]
    key = fold_key(token.rstrip("."))
    if key in _MORPH_FORMS:
        for form in _MORPH_FORMS[key]:
            form_terms = set(analyze_terms(form))
            if form_terms and form_terms not in options:
                options.append(form_terms)
    if expand_i:
        alt = _dotless_pair(token)
        if alt is not None:
            alt_terms = set(analyze_terms(alt))
            if alt_terms and alt_terms not in options:
                options.append(alt_terms)
    return [option for option in options if option]


def exact_anchors(tokens: tuple[str, ...]) -> tuple[str, ...]:
    """Digit-bearing or code-punctuated identifiers never participate in broadening."""
    words = (fold_key(token.rstrip(".")) for token in tokens)
    return tuple(word for word in words if not word.isalpha() and not _is_alpha_hyphen_compound(word))


def has_exact_anchors(text: str, anchors: tuple[str, ...]) -> bool:
    if not anchors:
        return True
    keys = document_words(text)
    for anchor in anchors:
        if anchor in keys:
            continue
        # A short numeric lookup may match the numeric part of a hyphenated code.
        if anchor.isdecimal() and any(anchor in re.split(r"[-_]", word) for word in keys):
            continue
        return False
    return True


def document_words(text: str) -> set[str]:
    normalized = unicodedata.normalize("NFKC", text)
    return {fold_key(item.group(0).rstrip(".")) for item in _TOKEN.finditer(normalized)}


def expansion_query(parsed: ParsedQuery) -> str | None:
    """Build one bounded candidate query. Prefix hits are validated in Markdown."""
    if not 2 <= len(parsed.tokens) <= 6:
        return None
    clauses = []
    broadened = False
    anchors = set(exact_anchors(parsed.tokens))
    for token in parsed.tokens:
        word = fold_key(token.rstrip("."))
        if word in anchors:
            clauses.append(_quote(word))
            continue
        options = [_clause(token, expand_i=parsed.expand_i)]
        options.extend(_quote(alias) for alias in _ALIASES.get(word, ()))
        if _approximate_word(word, turkish=parsed.expand_i):
            options.append(_quote(word[:3]) + "*")
        broadened |= len(options) > 1
        clauses.append("(" + " OR ".join(options) + ")")
    return " AND ".join(clauses) if broadened else None


def approximate_match(word: str, candidate: str, *, turkish: bool) -> bool:
    if not (_approximate_word(word, turkish=turkish) and candidate.isalpha() and word[:3] == candidate[:3]):
        return False
    if turkish:
        return bool(_turkish_forms(word) & _turkish_forms(candidate))
    return candidate.isascii() and _one_edit(word, candidate)


def equivalent_terms(token: str) -> set[str]:
    return {term for alias in _ALIASES.get(fold_key(token.rstrip(".")), ()) for term in analyze_terms(alias)}


def _approximate_word(word: str, *, turkish: bool) -> bool:
    return word.isalpha() and (len(word) >= 5 if turkish else word.isascii() and len(word) >= 6)


def _turkish_forms(word: str) -> set[str]:
    forms = {word}
    for suffix in _TR_SUFFIXES:
        if word.endswith(suffix) and len(word) - len(suffix) >= 4:
            forms.add(word[:-len(suffix)])
    return forms


def _one_edit(left: str, right: str) -> bool:
    if abs(len(left) - len(right)) > 1 or left == right:
        return False
    if len(left) > len(right):
        left, right = right, left
    start = next((i for i, (a, b) in enumerate(zip(left, right)) if a != b), len(left))
    if len(left) != len(right):
        return left[start:] == right[start + 1:]
    return left[start + 1:] == right[start + 1:] or (
        left[start:start + 2] == right[start:start + 2][::-1] and left[start + 2:] == right[start + 2:]
    )


def _strip_frames(tokens: list[str]) -> list[str]:
    keys = [fold_key(token) for token in tokens]
    drop = [False] * len(tokens)
    for frame in _FRAMES:
        positions: list[int] = []
        for part in frame:
            found = None
            for index, key in enumerate(keys):
                if not drop[index] and key == part and index not in positions:
                    found = index
                    break
            if found is None:
                positions = []
                break
            positions.append(found)
        if len(positions) == len(frame):
            for index in positions:
                drop[index] = True
    return [token for token, flagged in zip(tokens, drop) if not flagged]


def _clause(token: str, *, expand_i: bool) -> str:
    quoted = _quote(token)
    clauses = [quoted]
    key = fold_key(token.rstrip("."))
    if key in _MORPH_FORMS:
        for form in _MORPH_FORMS[key]:
            qform = _quote(form)
            if qform not in clauses:
                clauses.append(qform)
    if expand_i:
        alt = _dotless_pair(token)
        if alt is not None:
            qalt = _quote(alt)
            if qalt not in clauses:
                clauses.append(qalt)
    if len(clauses) == 1:
        return quoted
    return "(" + " OR ".join(clauses) + ")"


def _dotless_pair(token: str) -> str | None:
    if not any(ch in "iıİI" for ch in token):
        return None
    alt = token.translate(_I_SWAP)
    if alt == token:
        return None
    return alt


def _quote(token: str) -> str:
    return '"' + token.replace('"', '""') + '"'
