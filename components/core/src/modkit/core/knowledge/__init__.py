"""The knowledge base tooling: record schema, loader, generated navigation and the consistency check.

Records live in each component's ``knowledge/`` folder (see ``components/core/knowledge/README.md``).
``python -m modkit.core.knowledge render|check`` generates the navigation and checks the records; ``search`` finds
records by their words (``find``).
"""
from modkit.core.knowledge.find import installed_corpus, search

__all__ = ["installed_corpus", "search"]
