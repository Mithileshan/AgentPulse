"""Offline curated demo cards. These are NOT fresh web results or AI output."""
from dataclasses import dataclass

@dataclass(frozen=True)
class ResearchCard:
    title: str
    eyebrow: str
    blurb: str
    comparison: tuple[str, str, str]
    takeaway: str

SCENARIOS = {
    "frameworks": ResearchCard(
        title="FastAPI vs Flask vs Django",
        eyebrow="PYTHON WEB FRAMEWORKS",
        blurb="Compare three common approaches to building Python web services.",
        comparison=(
            "FastAPI — typed request models, automatic OpenAPI docs, and async-friendly endpoints.",
            "Flask — lightweight request routing with a flexible extension-based ecosystem.",
            "Django — batteries-included framework with ORM, admin, and authentication features.",
        ),
        takeaway="For a small typed API, FastAPI is a good starting point. Flask is useful for a minimal, flexible service; Django makes sense when you want its integrated web-app features. Choose based on requirements, not hype.",
    ),
    "retrieval": ResearchCard(
        title="Vector Search vs BM25 vs Hybrid Retrieval",
        eyebrow="RETRIEVAL ENGINEERING",
        blurb="Compare semantic similarity, lexical matching, and the combination of both.",
        comparison=(
            "Vector search — helpful for semantic similarity when the wording differs.",
            "BM25 — strong lexical baseline for exact terms, identifiers, and uncommon phrases.",
            "Hybrid retrieval — combines lexical and semantic candidates, with extra tuning and evaluation effort.",
        ),
        takeaway="Benchmark on your own queries rather than assuming one method always wins. Hybrid is promising when both keyword precision and semantic recall matter.",
    ),
    "cache": ResearchCard(
        title="Redis vs Valkey",
        eyebrow="BACKEND INFRASTRUCTURE",
        blurb="Explore two in-memory data stores with related history and differing governance paths.",
        comparison=(
            "Redis — mature in-memory data platform with broad client and integration support.",
            "Valkey — open-source fork of Redis 7.2 maintained by a Linux Foundation project.",
            "Selection — consider feature compatibility, licensing, operational support, and benchmarks.",
        ),
        takeaway="A small caching benchmark is a better comparison than headline claims. Review current licensing, features, and ecosystem support before committing.",
    ),
}


def match_research(topic: str) -> tuple[str, ResearchCard | None]:
    t = topic.casefold()
    if "fastapi" in t or "flask" in t or "django" in t:
        return "frameworks", SCENARIOS["frameworks"]
    if any(term in t for term in ("bm25", "vector", "rag", "retrieval", "hybrid")):
        return "retrieval", SCENARIOS["retrieval"]
    if "redis" in t or "valkey" in t or "cache" in t:
        return "cache", SCENARIOS["cache"]
    return "custom", None


def example_for(topic: str) -> tuple[str, str, list[str], str]:
    """Return curated offline examples, never claim a live search happened."""
    key, card = match_research(topic)
    if card:
        return card.eyebrow, card.blurb, list(card.comparison), card.takeaway
    return (
        "CUSTOM TOPIC — PROTOCOL DEMONSTRATION",
        f"This run demonstrates AG-UI event streaming using the topic: {topic}.",
        [
            "The frontend received lifecycle events describing the run.",
            "Structured tool-call events represented simulated backend work.",
            "A shared state snapshot and JSON Patch deltas updated progress.",
        ],
        "This is a protocol demonstration, not a factual research answer. Connect a real retrieval service or LLM before making claims about the custom topic.",
    )
