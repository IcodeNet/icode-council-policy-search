"""The stand-in embedding model and reranker that the tests and the demo use, so that everything runs offline.

They are course 4's `acme-thesaurus-384` and `acme-overlap-reranker` (Module 5's `search_store.py`, in
https://github.com/IcodeNet/icode-course-fde-retrieval), without its sample council. The embedding model is a hashing
model with a small thesaurus written for the council (so "emptied" and "collection" land in the same place); words
with digits are dropped, as a real model gives reference numbers little meaning. The reranker scores the words, and
the pairs of words, that a question and a paragraph share. A real deployment replaces both with real models of the
same shape: vectors of 384 numbers, and one score per question and paragraph.
"""

import hashlib
import re

import numpy as np

DIMENSIONS = 384
MODEL = "acme-thesaurus-384"

# The thesaurus: each group's name, and the words that mean much the same in the council's papers.
THESAURUS = {
    "collect": "collect collected collection collections collecting empty emptied emptying pick picked",
    "miss": "miss missed missing forgot skipped",
    "bin": "bin bins wheelie container containers",
    "garden": "garden green grass hedge cuttings",
    "report": "report reported tell contact",
    "park": "park parking car cars permit permits vehicle",
    "home": "home homes housing house tenancy",
    "pay": "pay fee fees charge charges cost price",
}
GROUP_OF = {word: group for group, words in THESAURUS.items() for word in words.split()}
STOP_WORDS = frozenset("a an and are be by for from has if in is it of on or our the to we when with you your".split())


def words_of(text: str) -> list[str]:
    """The words the stand-in reads: lower case, stop words and anything with a digit left out."""
    tokens = [t for t in text.lower().split() if not any(c.isdigit() for c in t)]
    return [w for t in tokens for w in re.findall(r"[a-z]+", t) if w not in STOP_WORDS]


def embed(text: str) -> np.ndarray:
    """The stand-in's vector: each word, or its thesaurus group, adds +1 or -1 at a hashed place; scaled to length 1."""
    vector = np.zeros(DIMENSIONS)
    for word in words_of(text):
        digest = hashlib.blake2b(GROUP_OF.get(word, word).encode("utf-8"), digest_size=8).digest()
        vector[int.from_bytes(digest[:4], "little") % DIMENSIONS] += 1.0 if digest[4] % 2 == 0 else -1.0
    norm = float(np.linalg.norm(vector))
    return (vector / norm if norm else vector).astype(np.float32)


RERANKER = "acme-overlap-reranker"


def rerank_score(question: str, paragraph: str) -> float:
    """The stand-in reranker's score for a question and a paragraph, read together: one point for each of the
    question's words (or thesaurus groups) that the paragraph has, and half a point more for each pair of the
    question's words that the paragraph has side by side, in the same order. Higher is more relevant.

    A real cross-encoder, such as cross-encoder/ms-marco-MiniLM-L6-v2, is a transformer that reads the question and
    the paragraph as one input; this stand-in only imitates that it sees both at once, so the tests stay offline.
    """
    asked = [GROUP_OF.get(w, w) for w in words_of(question)]
    said = [GROUP_OF.get(w, w) for w in words_of(paragraph)]
    pairs = set(zip(said, said[1:], strict=False))
    score = sum(1.0 for word in dict.fromkeys(asked) if word in said)
    score += sum(0.5 for pair in dict.fromkeys(zip(asked, asked[1:], strict=False)) if pair in pairs)
    return score
