
import ast
import operator
import re
import needle

from ddgs import DDGS


# ============================================================
# 1. WEB SEARCH ENGINE
# ============================================================

def search_web(query, limit=8):
    try:
        with DDGS() as ddgs:
            results = list(
                ddgs.text(query, max_results=limit)
            )

        return [
            {
                "title": item.get("title", ""),
                "text": item.get("body", ""),
                "url": item.get("href", "")
            }
            for item in results
        ]

    except Exception as error:
        print("Search error:", error)
        return []


# ============================================================
# 2. SAFE PYTHON CALCULATOR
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
    ast.UAdd: operator.pos
}


def safe_calculate(expression):

    try:
        tree = ast.parse(expression, mode="eval")

        def evaluate(node):

            if isinstance(node, ast.Expression):
                return evaluate(node.body)

            if isinstance(node, ast.Constant):
                if isinstance(node.value, (int, float)):
                    return node.value
                raise ValueError("Invalid number")

            if isinstance(node, ast.BinOp):
                operation = OPERATORS.get(type(node.op))

                if operation is None:
                    raise ValueError("Unsupported operator")

                left = evaluate(node.left)
                right = evaluate(node.right)

                if isinstance(node.op, ast.Pow) and abs(right) > 100:
                    raise ValueError("Exponent too large")

                return operation(left, right)

            if isinstance(node, ast.UnaryOp):
                operation = OPERATORS.get(type(node.op))

                if operation is None:
                    raise ValueError("Unsupported operator")

                return operation(evaluate(node.operand))

            raise ValueError("Unsupported expression")

        result = evaluate(tree)

        if isinstance(result, complex):
            raise ValueError("Complex result unsupported")

        return result

    except Exception as error:
        return f"Calculation error: {error}"


# ============================================================
# 3. UNIT CONVERSION
# ============================================================

UNIT_GROUPS = {

    "length": {
        "m": 1,
        "km": 1000,
        "cm": 0.01,
        "mm": 0.001,
        "mile": 1609.344,
        "ft": 0.3048,
        "inch": 0.0254
    },

    "mass": {
        "kg": 1,
        "g": 0.001,
        "mg": 0.000001,
        "lb": 0.45359237,
        "tonne": 1000
    },

    "time": {
        "s": 1,
        "sec": 1,
        "min": 60,
        "hour": 3600,
        "day": 86400
    },

    "data": {
        "byte": 1,
        "kb": 1000,
        "mb": 1000000,
        "gb": 1000000000,
        "tb": 1000000000000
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
# 4. EVIDENCE EXTRACTION
# ============================================================

def extract_sentences(results):

    sentences = []

    for result in results:

        if not isinstance(result, dict):
            continue

        text = re.sub(
            r"\s+",
            " ",
            str(result.get("text", ""))
        ).strip()

        if not text:
            continue

        parts = re.split(
            r"(?<=[.!?])\s+",
            text
        )

        for part in parts:

            part = part.strip()

            if len(part) < 30:
                continue

            sentences.append({
                "text": part,
                "title": result.get("title", ""),
                "url": result.get("url", "")
            })

    return sentences


# ============================================================
# 5. ANSWER RELEVANCE ENGINE
# ============================================================

STOP_WORDS = {
    "what", "why", "when", "where", "who",
    "how", "does", "do", "did", "is", "are",
    "was", "were", "the", "a", "an", "of",
    "in", "on", "to", "for", "and", "or",
    "with", "about", "explain", "describe",
    "tell", "me", "please", "can", "could"
}


def rank_evidence(sentences, query):

    query_words = {
        word
        for word in re.findall(r"\w+", query.lower())
        if word not in STOP_WORDS and len(word) > 2
    }

    ranked = []

    for index, item in enumerate(sentences):

        words = set(
            re.findall(r"\w+", item["text"].lower())
        )

        overlap = len(query_words & words)

        coverage = overlap / max(len(query_words), 1)

        length_score = min(len(item["text"]) / 180, 1)

        position_score = 0.2 if index < 3 else 0

        score = (
            coverage * 5
            + length_score
            + position_score
        )

        ranked.append((score, item))

    ranked.sort(
        key=lambda pair: pair[0],
        reverse=True
    )

    return ranked


# ============================================================
# 6. NATURAL-LANGUAGE ANSWER COMPILER
# ============================================================

def format_research(query, sources):

    sentences = extract_sentences(sources)

    if not sentences:
        return (
            "I couldn't find enough information "
            "to answer that question."
        )

    ranked = rank_evidence(sentences, query)

    selected = []
    selected_words = []
    seen = set()

    for score, item in ranked:

        text = item["text"]
        key = text.lower()

        if key in seen:
            continue

        words = set(
            re.findall(r"\w+", text.lower())
        )

        # Avoid sentences that repeat existing information
        repetitive = False

        for previous in selected_words:

            similarity = (
                len(words & previous)
                / max(len(words), 1)
            )

            if similarity > 0.65:
                repetitive = True
                break

        if repetitive:
            continue

        selected.append(item)
        selected_words.append(words)
        seen.add(key)

        if len(selected) >= 4:
            break

    if not selected:
        return "I couldn't find enough relevant information."

    # Compose a short descriptive answer
    description = " ".join(
        item["text"].strip()
        for item in selected
    )

    # Attach source references separately
    urls = list(dict.fromkeys(
        item["url"]
        for item in selected
        if item["url"]
    ))

    if urls:
        description += "\n\nSources:\n"

        for url in urls[:3]:
            description += "- " + url + "\n"

    return description.strip()


# ============================================================
# 7. NEEDLE TOOL CATALOGUE
# ============================================================

@needle.tool
def research(query: str):
    """
    Research a subject, concept, event, person,
    organisation, technology or general question.

    Args:
        query: The question or subject to research.
    """

    return {
        "operation": "RESEARCH",
        "query": query,
        "sources": search_web(query)
    }


@needle.tool
def compare(topic_a: str, topic_b: str):
    """
    Compare two subjects or concepts.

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
    """
    Retrieve evidence for checking a factual claim.

    Args:
        claim: The claim to investigate.
    """

    return {
        "operation": "VERIFY",
        "claim": claim,
        "sources": search_web(claim, 10)
    }


@needle.tool
def calculate(expression: str):
    """
    Perform mathematical calculations.

    Args:
        expression: Arithmetic expression.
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
    """
    Convert measurement units.

    Args:
        value: Numeric value.
        source_unit: Original unit.
        target_unit: Target unit.
    """

    return {
        "operation": "CONVERT",
        "value": value,
        "source_unit": source_unit,
        "target_unit": target_unit,
        "answer": convert_units(
            value,
            source_unit,
            target_unit
        )
    }


# ============================================================
# 8. NEEDLE AGENT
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
# 9. MIDDLE INTERPRETER
# ============================================================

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
            f"{result['value']} "
            f"{result['source_unit']} = "
            f"{result['answer']} "
            f"{result['target_unit']}"
        )

    if operation == "RESEARCH":

        return format_research(
            result["query"],
            result["sources"]
        )

    if operation == "VERIFY":

        return (
            "Claim: "
            + result["claim"]
            + "\n\n"
            + format_research(
                result["claim"],
                result["sources"]
            )
            + "\n\nNote: Retrieved evidence does not "
              "automatically establish that a claim is true."
        )

    if operation == "COMPARE":

        answer_a = format_research(
            result["topic_a"],
            result["evidence_a"]
        )

        answer_b = format_research(
            result["topic_b"],
            result["evidence_b"]
        )

        return (
            "Comparison\n\n"
            + result["topic_a"]
            + ":\n"
            + answer_a
            + "\n\n"
            + result["topic_b"]
            + ":\n"
            + answer_b
        )

    return str(result)


# ============================================================
# 10. GENERAL FALLBACK
# ============================================================

def fallback_answer(question):

    sources = search_web(question)

    return format_research(
        question,
        sources
    )


# ============================================================
# 11. RESPONSE HANDLER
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

        if not results:
            return fallback_answer(question)

        answers = []

        for result in results:

            answers.append(
                compile_result(result)
            )

        return "\n\n".join(answers)

    except Exception as error:

        return (
            "Execution error: "
            + str(error)
        )


# ============================================================
# 12. CHAT INTERFACE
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

        print("\nAssistant:\n")

        answer = handle_query(question)

        print(answer)
        print()


if __name__ == "__main__":
    main()
