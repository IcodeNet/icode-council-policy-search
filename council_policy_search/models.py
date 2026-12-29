"""The shapes that a search result and a model's answer take, and the model interface.

These are course 4's Module 6 `answers.py` (https://github.com/IcodeNet/icode-course-fde-retrieval), without its sample
passages: `Passage` is one paragraph as the search returns it, `Answer` is the shape the model is asked to reply in,
`ReplyModel` is our own interface, in the shape of course 2's step 7.1, so the code names no provider, and
`RecordedModel` plays invented replies from a JSON file. No reply comes from a real model, and no test calls one.
"""

import json
from collections.abc import Sequence
from datetime import date
from pathlib import Path
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict

DATA = Path(__file__).resolve().parent / "data"
Audience = Literal["public", "officers", "restricted"]


class Passage(BaseModel):
    """One paragraph of one version of a document, as the search returns it."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    document: str
    anchor: str
    title: str
    audience: Audience
    allowed: tuple[str, ...] = ()
    # Where the document lives: the policy library, or the committee system.
    system: Literal["policies", "committee"]
    version: int
    published_on: date
    # False for a version that a newer one has replaced.
    current: bool = True
    text: str

    @property
    def cited(self) -> str:
        """How an answer names this paragraph: "<document>/v<version>#<anchor>", so that two versions of one paragraph
        are never mistaken for each other."""
        return f"{self.document}/v{self.version}#{self.anchor}"


def may_see(passage: Passage, groups: Sequence[str]) -> bool:
    """Step 2.1's rule: public for everyone, officers for the officers group, restricted for its allowed groups."""
    if passage.audience == "public":
        return True
    if passage.audience == "officers":
        return "officers" in groups
    return bool(set(passage.allowed) & set(groups))


class Citation(BaseModel):
    """A paragraph an answer relies on, by its cited name, and the words of it that the answer quotes."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    passage: str
    quote: str


class Sentence(BaseModel):
    """One sentence of an answer, with the paragraphs it relies on."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    text: str
    citations: tuple[Citation, ...] = ()


class Answer(BaseModel):
    """The shape the model is asked to reply in, as JSON. `found` says whether the passages answer the question in
    full, in part or not at all, and `missing` names what they do not answer (step 6.2)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    found: Literal["all", "partly", "none"]
    missing: tuple[str, ...] = ()
    sentences: tuple[Sentence, ...] = ()


class ReplyModel(Protocol):
    """A model that is given a question and passages, and replies with text. Our own interface: no provider's SDK."""

    def reply(self, question: str, passages: Sequence[Passage]) -> str: ...


class RecordedModel:
    """Plays the reply written for each question in a replies file (data/council_replies.json unless another is
    given), and records what it was given. A question that has no reply raises KeyError: no reply is ever made up."""

    def __init__(self, path: Path = DATA / "council_replies.json") -> None:
        data = json.loads(path.read_text(encoding="utf-8"))
        self.replies: dict[str, str] = dict(data["replies"])
        self.calls: list[tuple[str, list[str]]] = []

    def reply(self, question: str, passages: Sequence[Passage]) -> str:
        self.calls.append((question, [p.cited for p in passages]))
        if question not in self.replies:
            raise KeyError(f"no reply written for {question!r}")
        return self.replies[question]
