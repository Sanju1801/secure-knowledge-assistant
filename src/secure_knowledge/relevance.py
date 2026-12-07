import re

from secure_knowledge.config import Settings
from secure_knowledge.models import SearchResult

UNIT_WORDS = {
    "amount",
    "day",
    "days",
    "hour",
    "hours",
    "month",
    "months",
    "number",
    "time",
    "week",
    "weeks",
    "year",
    "years",
}


def filter_relevant(
    question: str, results: list[SearchResult], settings: Settings
) -> list[SearchResult]:
    """Keep only results that are relevant enough to answer from.

    Shared by the LangGraph agent, POST /ask, and the MCP search tool so every
    entry point refuses the same way.
    """
    return [
        result
        for result in results
        if result.score >= settings.relevance_threshold
        and (settings.rerank_model != "lexical" or lexically_answerable(question, result))
    ]


def lexically_answerable(question: str, result: SearchResult) -> bool:
    generic = {
        "about",
        "and",
        "are",
        "can",
        "company",
        "does",
        "employee",
        "employees",
        "for",
        "from",
        "get",
        "give",
        "how",
        "into",
        "long",
        "many",
        "much",
        "must",
        "soon",
        "offer",
        "one",
        "the",
        "this",
        "policy",
        "procedure",
        "rule",
        "rules",
        "that",
        "what",
        "when",
        "where",
        "which",
        "who",
        "with",
        "within",
    }
    query_tokens = {
        _stem(token)
        for token in re.findall(r"[a-z0-9]+", question.lower())
        if token not in generic and len(token) > 2 and not token.isdigit()
    }
    passage = f"{result.section.heading} {result.section.content}".lower()
    reference_only_phrases = {
        "does not give the detailed",
        "does not repeat its figures",
        "does not set out",
        "please read that policy for entitlements",
    }
    if any(phrase in passage for phrase in reference_only_phrases):
        return False
    passage_tokens = {_stem(token) for token in re.findall(r"[a-z0-9]+", passage)}
    scoped_days = re.search(
        r"how many days of (.+?) (?:do|does|are|can)\b",
        question.lower(),
    )
    if scoped_days:
        topic_tokens = {
            _stem(token) for token in re.findall(r"[a-z0-9]+", scoped_days.group(1))
        }
        heading_tokens = {
            _stem(token)
            for token in re.findall(r"[a-z0-9]+", result.section.heading.lower())
        }
        if not topic_tokens.issubset(heading_tokens):
            return False
    scoped_process = re.search(
        r"stages of the (.+?) process\b",
        question.lower(),
    )
    if scoped_process and scoped_process.group(1) not in passage:
        return False
    # A question made only of unit words (e.g. "How many days?") names no topic.
    if not query_tokens - UNIT_WORDS:
        return False
    coverage = len(query_tokens & passage_tokens) / len(query_tokens)
    return coverage > 0.5


def _stem(token: str) -> str:
    irregular = {
        "acknowledged": "acknowledge",
        "acknowledges": "acknowledge",
        "approval": "approve",
        "approved": "approve",
        "paid": "pay",
        "payment": "pay",
        "repaid": "repay",
    }
    if token in irregular:
        return irregular[token]
    for suffix in ("ing", "ed", "s"):
        if token.endswith(suffix) and len(token) > len(suffix) + 3:
            return token[: -len(suffix)]
    return token
