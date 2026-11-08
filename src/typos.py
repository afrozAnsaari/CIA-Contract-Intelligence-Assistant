"""Correct one-letter typos in the contract name of a "Consider <name>; <question>" query.

Only the preamble is ever changed. A word is corrected only if ALL of these hold:
  - it has >= MIN_WORD_LEN letters and is a whole word found nowhere in any contract;
  - it is one edit (wrong, missing, extra or swapped letter) from a word of a contract title
    or party name, and that word is not just another form of it (Service / Services);
  - every such near word belongs to exactly one contract, and all corrected words agree on it.
A correction is reported to the user, and retrieval.py also requires the corrected name to route
to that contract. A word with several possible contracts is not corrected: those contracts are
offered as suggestions instead. When the user has selected a contract, only that contract's own
names are considered, so the search cannot move to a different contract.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .text import STOPWORDS, TOKEN_RE, _stem, title_from_document_id

MIN_WORD_LEN = 5
PARTY_HEAD_CHARS = 1500  # parties are named in the opening lines of a contract
_CAPITALISED_RE = re.compile(r"\b[A-Z][A-Za-z]+\b")


@dataclass
class NameFix:
    corrections: dict[str, str] = field(default_factory=dict)  # typed word -> known word (lowercase)
    document_id: str | None = None  # the single contract the corrections identify
    ambiguous_documents: set[str] = field(default_factory=set)  # suggestions when not corrected


def one_edit_apart(a: str, b: str) -> bool:
    """True if a and b differ by exactly one substitution, insertion, deletion or adjacent swap."""
    if a == b or abs(len(a) - len(b)) > 1:
        return False
    i = 0
    while i < min(len(a), len(b)) and a[i] == b[i]:
        i += 1
    if len(a) == len(b):
        if a[i + 1:] == b[i + 1:]:
            return True
        return a[i:i + 2] == b[i:i + 2][::-1] and a[i + 2:] == b[i + 2:]
    return a[i + 1:] == b[i:] if len(a) > len(b) else a[i:] == b[i + 1:]


def _words(text: str) -> list[str]:
    return [w for w in (t.lower() for t in TOKEN_RE.findall(text)) if w.isalpha()]


class ContractNames:
    def __init__(self, documents: dict[str, str]):
        self.corpus_words: set[str] = set()
        self.name_docs: dict[str, set[str]] = {}
        for doc_id, text in documents.items():
            self.corpus_words.update(_words(text))
            names = _words(title_from_document_id(doc_id)) + _words(
                " ".join(_CAPITALISED_RE.findall(text[:PARTY_HEAD_CHARS])))
            for w in names:
                if len(w) >= MIN_WORD_LEN:
                    self.name_docs.setdefault(w, set()).add(doc_id)
        self.corpus_words.update(self.name_docs)

    def _is_candidate_typo(self, word: str) -> bool:
        return len(word) >= MIN_WORD_LEN and word not in STOPWORDS and word not in self.corpus_words

    def correct(self, preamble: str, document_id: str | None = None) -> NameFix:
        """document_id: the contract the user selected; only its own names are then considered."""
        names = (self.name_docs if document_id is None else
                 {n: {document_id} for n, docs in self.name_docs.items() if document_id in docs})
        fixes: dict[str, str] = {}
        decided: set[str] = set()
        ambiguous: set[str] = set()
        for word in dict.fromkeys(_words(preamble)):
            if not self._is_candidate_typo(word):
                continue
            near = [n for n in names if one_edit_apart(word, n) and _stem(n) != _stem(word)]
            docs = set().union(*(names[n] for n in near)) if near else set()
            if len(near) == 1 and len(docs) == 1:
                fixes[word] = near[0]
                decided |= docs
            else:
                ambiguous |= docs
        if len(decided) == 1:
            return NameFix(fixes, next(iter(decided)))
        return NameFix(ambiguous_documents=ambiguous | decided)  # no fix, or fixes that disagree

    @staticmethod
    def apply(preamble: str, corrections: dict[str, str]) -> str:
        """Replace whole words only, leaving the rest of the preamble untouched."""
        return TOKEN_RE.sub(lambda m: corrections.get(m.group(0).lower(), m.group(0)), preamble)
