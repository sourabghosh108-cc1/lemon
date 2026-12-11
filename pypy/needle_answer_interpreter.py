"""
Needle + Python Answer Interpreter (prototype v1)

Needle chooses an operation. Python executes it and turns the returned
evidence into a readable, source-linked answer.

This does NOT use another language model. The first version is deliberately
extractive: it ranks and organises search snippets instead of inventing
free-form explanations.
"""

from __future__ import annotations

import re
import sys
from typing import Any

import needle
from ddgs import DDGS


# ---------- 1. Tools exposed to Needle ----------

@needle.tool
def search_web(query: str, max_results: int = 5) -> dict[str, Any]:
    """Search the public web for information relevant to a question.

    Args:
        query: A concise web search query.
        max_results: Number of results to retrieve, between 1 and 8.
    """
    max_results = max(1, min(int(max_results), 8))

    try:
        raw_results = DDGS().text(query, max_results=max_results)
        items = []

        for item in raw_results:
            title = item.get("title") or "Untitled source"
            url = item.get("href") or item.get("url") or ""
            snippet = item.get("body") or item.get("snippet") or ""

            if url and snippet:
                items.append({
                    "title": str(title).strip(),
                    "url": str(url).strip(),
                    "snippet": str(snippet).strip(),
                })

        return {
            "operation": "SEARCH",
            "query": query,
            "items": items,
            "count": len(items),
        }

    except Exception as exc:
        return {
            "operation": "SEARCH",
            "query": query,
            "items": [],
            "count": 0,
            "error": f"Search failed: {type(exc).__name__}: {exc}",
        }


# ---------- 2. The middle engine: intermediate representation ----------

STOP_WORDS = {
    "the", "a", "an", "is", "are", "was", "were", "what", "why", "how",
    "who", "when", "where", "which", "does", "do", "did", "can", "could",
    "would", "should", "explain", "tell", "me", "about", "for", "to",
    "of", "in", "on", "at", "and", "or", "with", "from", "by", "it",
    "this", "that", "these", "those", "please", "give", "show",
}


def terms(text: str) -> set[str]:
    words = re.findall(r"[a-zA-Z0-9][a-zA-Z0-9'-]*", text.lower())
    return {w for w in words if len(w) > 2 and w not in STOP_WORDS}


def split_sentences(text: str) -> list[str]:
    # Lightweight sentence segmentation; no NLP model required.
    chunks = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9])", text.strip())
    return [c.strip() for c in chunks if len(c.strip()) > 35]


def collect_search_items(value: Any) -> list[dict[str, str]]:
    """Find search-result records inside Needle's returned tool results."""
    found: list[dict[str, str]] = []

    def walk(obj: Any) -> None:
        if isinstance(obj, dict):
            if obj.get("operation") == "SEARCH" and isinstance(obj.get("items"), list):
                for item in obj["items"]:
                    if isinstance(item, dict):
                        found.append({
                            "title": str(item.get("title", "Untitled source")),
                            "url": str(item.get("url", "")),
                            "snippet": str(item.get("snippet", "")),
                        })
            else:
                for child in obj.values():
                    walk(child)
        elif isinstance(obj, list):
            for child in obj:
                walk(child)

    walk(value)

    # Remove duplicate URLs while preserving order.
    unique = []
    seen = set()
    for item in found:
        key = item["url"] or item["title"]
        if key not in seen:
            seen.add(key)
            unique.append(item)
    return unique


# ---------- 3. Interpreter: evidence -> answer structure ----------

def interpret(prompt: str, tool_results: Any) -> str:
    sources = collect_search_items(tool_results)

    if not sources:
        return (
            "I couldn't produce an evidence-based answer. Needle did not "
            "execute a search operation, or the search returned no usable "
            "results. Try rephrasing the question."
        )

    query_terms = terms(prompt)
    ranked_sentences: list[tuple[float, str, dict[str, str]]] = []

    for source in sources:
        for sentence in split_sentences(source["snippet"]):
            sentence_terms = terms(sentence)
            if not sentence_terms:
                continue

            overlap = len(query_terms & sentence_terms)
            coverage = overlap / max(1, len(query_terms))
            density = overlap / max(1, len(sentence_terms))
            score = (coverage * 0.7) + (density * 0.3)

            if score > 0:
                ranked_sentences.append((score, sentence, source))

    ranked_sentences.sort(key=lambda row: row[0], reverse=True)

    # Avoid repeating near-identical snippets.
    selected: list[tuple[str, dict[str, str]]] = []
    seen_sentence_terms: list[set[str]] = []

    for score, sentence, source in ranked_sentences:
        current_terms = terms(sentence)
        if any(
            len(current_terms & previous) / max(1, len(current_terms | previous)) > 0.72
            for previous in seen_sentence_terms
        ):
            continue

        selected.append((sentence, source))
        seen_sentence_terms.append(current_terms)

        if len(selected) == 4:
            break

    if not selected:
        selected = [
            (source["snippet"], source)
            for source in sources[:3]
            if source["snippet"]
        ]

    lines = ["Here is what the search evidence says:\n"]

    for index, (sentence, source) in enumerate(selected, start=1):
        lines.append(f"{index}. {sentence}")

    lines.append("\nSources:")
    used_urls = set()
    source_number = 1

    for _, source in selected:
        url = source["url"]
        if url and url not in used_urls:
            used_urls.add(url)
            lines.append(f"[{source_number}] {source['title']} - {url}")
            source_number += 1

    lines.append(
        "\nNote: This prototype ranks and combines retrieved evidence. "
        "It does not yet perform deep semantic synthesis or independently "
        "verify whether sources agree."
    )

    return "\n".join(lines)


# ---------- 4. Application loop ----------

def main() -> None:
    print("Needle Answer Interpreter v1")
    print("Needle selects tools; the Python interpreter builds the answer.")
    print("Type 'exit' to quit.\n")

    # Reuse one agent so the model and its tool definitions stay loaded.
    agent = needle.Needle(tools=[search_web])

    while True:
        try:
            prompt = input("You: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nGoodbye.")
            break

        if prompt.lower() in {"exit", "quit"}:
            print("Goodbye.")
            break

        if not prompt:
            continue

        try:
            response = agent.run(prompt)
            results = response.get("results", [])
            answer = interpret(prompt, results)
            print(f"\nAssistant:\n{answer}\n")

            # Useful diagnostics while developing the interpreter.
            confidence = response.get("confidence")
            if confidence is not None:
                print(f"[Needle confidence: {confidence:.2f}]\n")

        except Exception as exc:
            print(f"\nRuntime error: {type(exc).__name__}: {exc}\n")
            print("Check that cactus-needle and ddgs are installed.\n")


if __name__ == "__main__":
    main()
