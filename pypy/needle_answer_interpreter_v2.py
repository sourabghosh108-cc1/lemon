# Needle Answer Interpreter v2.1

```python
import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

import needle
from ddgs import DDGS


# ==================================================
# 1. SEARCH TOOL
# ==================================================

@needle.tool
def search_web(query: str, max_results: int = 6) -> dict:
    """Search the web for information relevant to a question."""
    try:
        max_results = max(1, min(int(max_results), 8))
        results = DDGS().text(query, max_results=max_results)

        items = []

        for result in results:
            url = result.get("href") or result.get("url", "")
            snippet = result.get("body") or result.get("snippet", "")

            if url and snippet:
                items.append({
                    "title": result.get("title", "Untitled"),
                    "url": url,
                    "snippet": snippet
                })

        return {
            "operation": "SEARCH",
            "query": query,
            "items": items
        }

    except Exception as error:
        return {
            "operation": "SEARCH",
            "query": query,
            "items": [],
            "error": str(error)
        }


# ==================================================
# 2. DATA STRUCTURES
# ==================================================

@dataclass
class Source:
    title: str
    url: str
    snippet: str

    @property
    def domain(self):
        return urlparse(self.url).netloc.lower().removeprefix("www.")


@dataclass
class Evidence:
    sentence: str
    source: Source
    score: float
    terms: set


@dataclass
class Instruction:
    opcode: str
    arguments: dict


@dataclass
class Program:
    question: str
    instructions: list


# ==================================================
# 3. TEXT PROCESSING
# ==================================================

STOP_WORDS = {
    "the", "and", "for", "are", "was", "were", "what",
    "why", "how", "who", "when", "where", "which",
    "does", "did", "can", "could", "would", "should",
    "about", "with", "from", "this", "that", "have",
    "has", "had", "between", "compare", "comparison",
    "difference", "differences", "versus", "explain"
}


def get_terms(text):
    words = re.findall(r"[a-zA-Z0-9'-]+", text.lower())

    return {
        word for word in words
        if len(word) > 2 and word not in STOP_WORDS
    }


def split_sentences(text):
    parts = re.split(r"(?<=[.!?])\s+", text.strip())

    return [
        part.strip()
        for part in parts
        if len(part.strip()) > 25
    ]


def similarity(a, b):
    if not a or not b:
        return 0

    return len(a & b) / len(a | b)


# ==================================================
# 4. COMPILER
# ==================================================

def detect_intent(question):
    q = question.lower()

    if re.search(r"\b(compare|comparison|difference|differences|versus|vs)\b", q):
        return "COMPARE"

    if re.search(r"\b(why|how|cause|causes|reason|reasons)\b", q):
        return "EXPLAIN"

    if re.search(r"\b(list|examples|types|kinds)\b", q):
        return "LIST"

    return "ANSWER"


def compile_question(question):
    intent = detect_intent(question)

    instructions = [
        Instruction("LOAD"),
        Instruction("EXTRACT", {"limit": 8})
    ]

    if intent == "COMPARE":
        instructions.append(Instruction("COMPARE", {}))

    elif intent == "EXPLAIN":
        instructions.append(Instruction("INFER", {}))

    elif intent == "LIST":
        instructions.append(Instruction("GROUP", {}))

    instructions.extend([
        Instruction("VERIFY", {}),
        Instruction("RESPOND", {"intent": intent})
    ])

    return Program(question, instructions)


def display_program(program):
    print("\n[Compiled DSL]")

    for index, instruction in enumerate(
        program.instructions, 1
    ):
        print(
            f"{index}. {instruction.opcode} "
            f"{instruction.arguments}"
        )

    print()


# ==================================================
# 5. RESULT NORMALISATION
# ==================================================

def load_sources(data: Any):
    sources = []
    seen = set()

    def walk(obj):
        if isinstance(obj, dict):

            if (
                obj.get("operation") == "SEARCH"
                and isinstance(obj.get("items"), list)
            ):
                for item in obj["items"]:

                    if not isinstance(item, dict):
                        continue

                    url = str(item.get("url", "")).strip()
                    snippet = str(item.get("snippet", "")).strip()

                    if url and snippet and url not in seen:
                        seen.add(url)

                        sources.append(
                            Source(
                                str(item.get("title", "Untitled")),
                                url,
                                snippet
                            )
                        )

            else:
                for value in obj.values():
                    walk(value)

        elif isinstance(obj, list):
            for item in obj:
                walk(item)

        # Needle SDK versions may return structured objects.
        elif hasattr(obj, "model_dump"):
            walk(obj.model_dump())

        elif hasattr(obj, "__dict__"):
            walk(vars(obj))

    walk(data)

    return sources


# ==================================================
# 6. INTERPRETER OPERATIONS
# ==================================================

def execute_extract(question, sources, limit=8):
    question_terms = get_terms(question)
    candidates = []

    for source in sources:

        for sentence in split_sentences(source.snippet):

            sentence_terms = get_terms(sentence)

            if not sentence_terms:
                continue

            overlap = len(question_terms & sentence_terms)

            coverage = overlap / max(1, len(question_terms))
            density = overlap / max(1, len(sentence_terms))

            score = coverage * 0.7 + density * 0.3

            if score > 0:
                candidates.append(
                    Evidence(
                        sentence,
                        source,
                        score,
                        sentence_terms
                    )
                )

    candidates.sort(
        key=lambda item: item.score,
        reverse=True
    )

    selected = []

    for candidate in candidates:

        duplicate = any(
            similarity(candidate.terms, old.terms) > 0.72
            for old in selected
        )

        if not duplicate:
            selected.append(candidate)

        if len(selected) >= limit:
            break

    return selected


def execute_compare(question, evidence):

    patterns = [
        r"compare\s+(.+?)\s+(?:and|with|to|vs\.?|versus)\s+(.+?)(?:\s+(?:in|on|for|by)\s+.+)?$",
        r"difference(?:s)?\s+between\s+(.+?)\s+and\s+(.+?)(?:\s+(?:in|on|for|by)\s+.+)?$"
    ]

    entities = []

    for pattern in patterns:
        match = re.search(
            pattern,
            question.strip(),
            re.IGNORECASE
        )

        if match:
            entities = [
                part.strip(" ?.,")
                for part in match.groups()
            ]
            break

    if len(entities) != 2:
        return {}

    comparison = {
        entity: [] for entity in entities
    }

    for item in evidence:

        sentence = item.sentence.lower()

        matches = [
            entity for entity in entities
            if all(
                term in sentence
                for term in get_terms(entity)
            )
        ]

        if len(matches) == 1:
            comparison[matches[0]].append(item)

    return comparison


def execute_infer(evidence):

    causal_words = [
        "because",
        "therefore",
        "as a result",
        "leads to",
        "causes",
        "caused by",
        "due to",
        "resulting in"
    ]

    return [
        item for item in evidence
        if any(
            word in item.sentence.lower()
            for word in causal_words
        )
    ]


def execute_verify(evidence):

    groups = []
    used = set()

    for index, item in enumerate(evidence):

        if index in used:
            continue

        group = [item]
        used.add(index)

        for other_index in range(
            index + 1, len(evidence)
        ):

            if other_index in used:
                continue

            other = evidence[other_index]

            if item.source.domain == other.source.domain:
                continue

            if similarity(
                item.terms,
                other.terms
            ) >= 0.30:

                group.append(other)
                used.add(other_index)

        groups.append(group)

    return groups


# ==================================================
# 7. RESPONSE COMPOSER
# ==================================================

def compose_answer(question, intent, evidence, comparison=None):

    if not evidence:
        return "No usable search evidence was retrieved."

    output = []

    if intent == "COMPARE" and comparison:

        output.append("COMPARISON\n")

        for entity, items in comparison.items():

            output.append(f"\n{entity}:")

            if items:
                for item in items[:3]:
                    output.append(
                        "- " + item.sentence
                    )
            else:
                output.append(
                    "- No directly attributable evidence found."
                )

    else:

        output.append("ANSWER\n")

        for index, item in enumerate(
            evidence[:6], 1
        ):
            output.append(
                f"{index}. {item.sentence}"
            )

    output.append("\nSOURCES\n")

    seen = set()
    number = 1

    for item in evidence:

        source = item.source

        if source.url not in seen:

            seen.add(source.url)

            output.append(
                f"[{number}] {source.title}\n"
                f"{source.url}"
            )

            number += 1

    output.append(
        "\nNote: Evidence overlap is not proof of factual correctness. "
        "Verify important claims against the original sources."
    )

    return "\n".join(output)


# ==================================================
# 8. VIRTUAL MACHINE
# ==================================================

def execute_program(program, sources):

    evidence = []
    comparison = {}
    verified = []

    for instruction in program.instructions:

        opcode = instruction.opcode

        if opcode == "LOAD":
            pass

        elif opcode == "EXTRACT":

            evidence = execute_extract(
                program.question,
                sources,
                instruction.arguments.get("limit", 8)
            )

        elif opcode == "COMPARE":

            comparison = execute_compare(
                program.question,
                evidence
            )

        elif opcode == "INFER":

            causal = execute_infer(evidence)

            if causal:
                evidence = causal

        elif opcode == "GROUP":
            pass

        elif opcode == "VERIFY":

            verified = execute_verify(evidence)

        elif opcode == "RESPOND":

            return compose_answer(
                program.question,
                instruction.arguments["intent"],
                evidence,
                comparison
            )

    return "Program completed without a response instruction."


# ==================================================
# 9. MAIN APPLICATION
# ==================================================

def main():

    print("Needle Answer Interpreter v2.1")
    print("Type 'exit' to quit.")
    print("Use 'plan ' before a prompt to inspect the DSL.\n")

    agent = needle.Needle(tools=[search_web])

    while True:

        try:
            prompt = input("You: ").strip()

        except (KeyboardInterrupt, EOFError):
            print("\nGoodbye.")
            break

        if prompt.lower() in ("exit", "quit"):
            break

        if not prompt:
            continue

        inspect = False

        if prompt.lower().startswith("plan "):
            inspect = True
            prompt = prompt[5:].strip()

        try:

            response = agent.run(prompt)

            # Inspect the SDK response rather than assuming one
            # particular response field contains tool results.
            print(
                "\n[Needle response type]:",
                type(response).__name__
            )

            if isinstance(response, dict):
                print(
                    "[Needle response keys]:",
                    list(response.keys())
                )

            sources = load_sources(response)

            # Fallback: still test the interpreter if Needle did
            # not call the search function.
            if not sources:

                print(
                    "[Fallback] Needle returned no recognised "
                    "search results. Executing Python search."
                )

                fallback = search_web(prompt)
                sources = load_sources(fallback)

            print(
                f"[Evidence sources loaded]: {len(sources)}"
            )

            program = compile_question(prompt)

            if inspect:
                display_program(program)

            answer = execute_program(
                program,
                sources
            )

            print("\nAssistant:\n")
            print(answer)
            print()

            if isinstance(response, dict):
                confidence = response.get("confidence")

                if confidence is not None:
                    print(
                        f"[Needle confidence: {confidence}]"
                    )

        except Exception as error:

            print(
                f"\nRuntime error: "
                f"{type(error).__name__}: {error}\n"
            )


if __name__ == "__main__":
    main()
```
