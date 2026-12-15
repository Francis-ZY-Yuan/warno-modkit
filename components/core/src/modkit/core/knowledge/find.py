"""Finding records by their words: ``search``, over the public records of the installed components by default.

``python -m modkit.core.knowledge search WORDS`` prints its hits, one a line.
"""
from __future__ import annotations

import functools
import re

from modkit.core.knowledge import corpus as kcorpus


@functools.cache
def installed_corpus() -> kcorpus.Corpus:
    """The records of the installed components, public ones only: what is found here may be sent to an AI."""
    return kcorpus.load(kcorpus.discover()).restricted("public")


def search(q: str, limit: int = 8, corpus: kcorpus.Corpus | None = None) -> list[dict]:
    """The records that match ``q``, best first, as ``{id, kind, status, summary}``. A word in the ID or summary counts
    more than one in the body; more words matched beat more weight. ``corpus`` defaults to ``installed_corpus()``."""
    corpus = installed_corpus() if corpus is None else corpus
    words = set(re.findall(r"[a-z0-9]+", q.lower()))
    found = []
    for r in [*corpus.mechanisms.values(), *corpus.lessons.values(), *corpus.trials.values()]:
        if r.record_kind == "trial":
            status, summary = r.outcome, r.result or r.symptom or r.cause
        else:
            status, summary = getattr(r, "status", ""), r.title
        head, body = f"{r.id} {summary}".lower(), r.body.lower()
        hits = [5 if w in head else 1 if w in body else 0 for w in words]
        if any(hits):
            rank = sum(h > 0 for h in hits), sum(hits)
            found.append((rank, {"id": r.id, "kind": r.record_kind, "status": status, "summary": summary}))
    found.sort(key=lambda x: x[0], reverse=True)  # stable: mechanisms before lessons before trials
    return [record for _, record in found[:limit]]


def line(hit: dict) -> str:
    """A hit as one line of text."""
    return f"{hit['id']}  {hit['kind']}  {hit['status']}  {hit['summary']}"
