
import ast
import operator
import re
from datetime import datetime
from typing import Literal

import needle
from ddgs import DDGS


# ============================================================
# 1. WEB SEARCH
# ============================================================

def search_web(query, limit=8):
    try:
        with DDGS() as ddgs:
            results = list(ddgs.text(query, max_results=limit))

        return [
            {
                "title": x.get("title", ""),
                "snippet": x.get("body", ""),
                "url": x.get("href", "")
            }
            for x in results
        ]
    except Exception as error:
        return [{"error": str(error)}]


# ============================================================
# 2. PYTHON EXECUTION ENGINE
# ============================================================

OPERATORS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
    ast.USub: operator.neg,
    ast.UAdd: operator.pos,
}


def safe_calculate(expression):
    """Evaluate arithmetic without executing arbitrary Python."""
    try:
        tree = ast.parse(expression, mode="eval")

        def evaluate(node):
            if isinstance(node, ast.Expression):
                return evaluate(node.body)

            if isinstance(node, ast.Constant):
                if isinstance(node.value, (int, float)):
                    return node.value
                raise ValueError("Invalid constant")

            if isinstance(node, ast.BinOp):
                op = OPERATORS.get(type(node.op))
                if not op:
                    raise ValueError("Unsupported operator")

                left = evaluate(node.left)
                right = evaluate(node.right)

                if isinstance(node.op, ast.Pow) and abs(right) > 100:
                    raise ValueError("Exponent too large")

                return op(left, right)

            if isinstance(node, ast.UnaryOp):
                op = OPERATORS.get(type(node.op))
                if not op:
                    raise ValueError("Unsupported operator")
                return op(evaluate(node.operand))

            raise ValueError("Unsupported expression")

        result = evaluate(tree)

        if isinstance(result, complex):
            raise ValueError("Complex results are unsupported")

        return result

    except Exception as error:
        return f"Calculation error: {error}"


# ============================================================
# 3. UNIT CONVERSION ENGINE
# ============================================================

UNIT_GROUPS = {
    "length": {
        "m": 1, "km": 1000, "cm": 0.01,
        "mm": 0.001, "mile": 1609.344,
        "ft": 0.3048, "inch": 0.0254
    },
    "mass": {
        "kg": 1, "g": 0.001, "mg": 0.000001,
        "lb": 0.45359237, "tonne": 1000
    },
    "time": {
        "s": 1, "sec": 1, "min": 60,
        "hour": 3600, "day": 86400
    },
    "data": {
        "byte": 1, "kb": 1000, "mb": 1000000,
        "gb": 1000000000, "tb": 1000000000000
    }
}


def convert_units(value, source, target):
    source = source.lower().strip()
    target = target.lower().strip()

    if source in ("c", "celsius") and target in ("f", "fahrenheit"):
        return value * 9 / 5 + 32

    if source in ("f", "fahrenheit") and target in ("c", "celsius"):
        return (value - 32) * 5 / 9

    for group in UNIT_GROUPS.values():
        if source in group and target in group:
            return value * group[source] / group[target]

    return "Unsupported or incompatible units."


# ============================================================
# 4. EVIDENCE PROCESSOR
# ============================================================

def clean_text(text):
    return re.sub(r"\s+", " ", str(text)).strip()


def extract_sentences(results):
    sentences = []

    for result in results:
        if not isinstance(result, dict):
            continue

        snippet = clean_text(result.get("snippet", ""))

        if not snippet:
            continue

        for sentence in re.split(r"(?<=[.!?])\s+", snippet):
            if len(sentence) > 30:
                sentences.append({
                    "text": sentence,
                    "title": result.get("title", ""),
                    "url": result.get("url", "")
                })

    return sentences


def rank_evidence(sentences, query):
    terms = set(re.findall(r"\w+", query.lower()))
    ranked = []

    for item in sentences:
        words = set(re.findall(r"\w+", item["text"].lower()))
        score = len(terms & words)

        if score:
            ranked.append((score, item))

    ranked.sort(key=lambda x: x[0], reverse=True)

    output = []
    seen = set()

    for score, item in ranked:
        key = item["text"].lower()

        if key not in seen:
            seen.add(key)
            output.append(item)

    return output


# ============================================================
# 5. NEEDLE TOOL CATALOGUE
# ============================================================

@needle.tool
def research(query: str):
    """Search for information about a subject, event, person,
    concept, organisation, technology or general question.

    Args:
        query: The subject or question to research.
    """
    return {
        "operation": "RESEARCH",
        "query": query,
        "sources": search_web(query)
    }


@needle.tool
def compare(topic_a: str, topic_b: str):
    """Compare two subjects, countries, technologies,
    concepts, organisations or other entities.

    Args:
        topic_a: First subject.
        topic_b: Second subject.
    """
    return {
        "operation": "COMPARE",
        "topic_a": topic_a,
        "topic_b": topic_b,
        "evidence_a": search_web(topic_a),
        "evidence_b": search_web(topic_b)
    }


@needle.tool
def verify(claim: str):
    """Find evidence relevant to checking a factual claim.

    Args:
        claim: The claim that needs verification.
    """
    return {
        "operation": "VERIFY",
        "claim": claim,
        "sources": search_web(claim, 10)
    }


@needle.tool
def calculate(expression: str):
    """Calculate a mathematical expression.

    Args:
        expression: An arithmetic expression.
    """
    return {
        "operation": "CALCULATE",
        "expression": expression,
        "answer": safe_calculate(expression)
    }


@needle.tool
def unit_conversion(
    value: float,
    source_unit: str,
    target_unit: str
):
    """Convert a value between supported measurement units.

    Args:
        value: Numeric value to convert.
        source_unit: Original unit.
        target_unit: Desired unit.
    """
    return {
        "operation": "CONVERT",
        "value": value,
        "source_unit": source_unit,
        "target_unit": target_unit,
        "answer": convert_units(value, source_unit, target_unit)
    }


# ============================================================
# 6. NEEDLE AGENT
# ============================================================

agent = needle.Needle(
    tools=[
        research,
        compare,
        verify,
        calculate,
        unit_conversion
    ]
)


# ============================================================
# 7. MIDDLE INTERPRETER / ANSWER COMPILER
# ============================================================

def format_research(query, sources):
    evidence = rank_evidence(
        extract_sentences(sources),
        query
    )

    if not evidence:
        return "No sufficiently relevant evidence was retrieved."

    output = []

    for item in evidence[:7]:
        output.append("- " + item["text"])

        if item["title"]:
            output.append("  " + item["title"])

        if item["url"]:
            output.append("  Source: " + item["url"])

    return "\n".join(output)


def compile_result(result):

    if not isinstance(result, dict):
        return str(result)

    operation = result.get("operation")

    if operation == "CALCULATE":
        return (
            f"{result['expression']} = "
            f"{result['answer']}"
        )

    if operation == "CONVERT":
        return (
            f"{result['value']} {result['source_unit']} = "
            f"{result['answer']} {result['target_unit']}"
        )

    if operation == "RESEARCH":
        return format_research(
            result["query"],
            result["sources"]
        )

    if operation == "VERIFY":
        return (
            "Claim: " + result["claim"] + "\n\n"
            + "Relevant evidence:\n"
            + format_research(
                result["claim"],
                result["sources"]
            )
            + "\n\nEvidence is not, by itself, proof "
              "that the claim is true."
        )

    if operation == "COMPARE":
        return (
            "COMPARISON\n\n"
            + result["topic_a"] + "\n"
            + format_research(
                result["topic_a"],
                result["evidence_a"]
            )
            + "\n\n"
            + result["topic_b"] + "\n"
            + format_research(
                result["topic_b"],
                result["evidence_b"]
            )
        )

    return str(result)


# ============================================================
# 8. GENERAL FALLBACK
# ============================================================

def fallback_answer(question):
    """Used when Needle does not select an available tool."""
    sources = search_web(question)

    return (
        "I could not identify a specialised operation. "
        "Here is the relevant retrieved information:\n\n"
        + format_research(question, sources)
    )


# ============================================================
# 9. RESPONSE HANDLER
# ============================================================

def handle_query(question):

    try:
        response = agent.run(
            question,
            max_steps=6,
            max_new_tokens=512
        )

        if not isinstance(response, dict):
            return str(response)

        results = response.get("results", [])

        if results:
            answers = []

            for result in results:
                answers.append(compile_result(result))

            return "\n\n".join(answers)

        return fallback_answer(question)

    except Exception as error:
        return f"Execution error: {error}"


# ============================================================
# 10. CONVERSATIONAL INTERFACE
# ============================================================

def main():

    print("=" * 55)
    print("NEEDLE PYTHON ASSISTANT")
    print("Needle 3 + Python Interpreter")
    print("=" * 55)
    print("Type exit to quit.\n")

    while True:

        question = input("You: ").strip()

        if question.lower() in ("exit", "quit"):
            print("Assistant: Goodbye.")
            break

        if not question:
            continue

        print("\nAssistant:")
        print(handle_query(question))
        print()


if __name__ == "__main__":
    main()
