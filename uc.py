import argparse
import csv
import io
import json
import re
import sys
from pathlib import Path
from datetime import datetime
from xml.etree import ElementTree

# ============================================================
# AAROHI UNIVERSAL CREATOR
# Local AI-powered file creator using LemonTextModel.gguf
# ============================================================

BASE_DIR = Path(__file__).resolve().parent
MODEL_PATH = BASE_DIR / "LemonTextModel.gguf"
OUTPUT_DIR = BASE_DIR / "Aarohi_Created_Files"

DEFAULT_CONTEXT = 4096
DEFAULT_TOKENS = 1800

# ============================================================
# FILE TYPE CLASSIFICATION
# ============================================================

DOCUMENT_FORMATS = {
    ".pdf", ".docx", ".txt", ".md", ".rtf", ".html"
}

SPREADSHEET_FORMATS = {
    ".xlsx", ".csv"
}

PRESENTATION_FORMATS = {
    ".pptx"
}

STRUCTURED_FORMATS = {
    ".json", ".xml", ".yaml", ".yml", ".toml"
}

CODE_FORMATS = {
    ".py": "Python",
    ".cpp": "C++",
    ".c": "C",
    ".h": "C/C++ Header",
    ".java": "Java",
    ".js": "JavaScript",
    ".ts": "TypeScript",
    ".html": "HTML",
    ".css": "CSS",
    ".php": "PHP",
    ".go": "Go",
    ".rs": "Rust",
    ".cs": "C#",
    ".swift": "Swift",
    ".kt": "Kotlin",
    ".rb": "Ruby",
    ".lua": "Lua",
    ".sql": "SQL",
    ".sh": "Shell",
    ".ps1": "PowerShell",
    ".bat": "Batch",
}

# ============================================================
# LOAD MODEL
# ============================================================

class AarohiModel:

    def __init__(self, model_path, context=DEFAULT_CONTEXT):
        try:
            from llama_cpp import Llama
        except ImportError:
            raise RuntimeError(
                "llama-cpp-python is missing.\n"
                "Install it using:\n"
                "pip install llama-cpp-python"
            )

        if not model_path.exists():
            raise FileNotFoundError(
                f"Model not found: {model_path}"
            )

        print(f"\n[MODEL] Loading {model_path.name} ...")

        self.llm = Llama(
            model_path=str(model_path),
            n_ctx=context,
            n_threads=4,
            n_gpu_layers=0,
            verbose=False,
            repeat_penalty=1.12
        )

        print("[MODEL] Ready.\n")

    def generate(self, prompt, max_tokens=DEFAULT_TOKENS):

        result = self.llm.create_completion(
            prompt=prompt,
            max_tokens=max_tokens,
            temperature=0.65,
            top_p=0.90,
            repeat_penalty=1.12,
            echo=False
        )

        return result["choices"][0]["text"].strip()


# ============================================================
# PROMPT ENGINE
# ============================================================

def build_prompt(request, extension):

    if extension in DOCUMENT_FORMATS:

        return f"""
You are Aarohi, a professional writing and document creation AI.

TASK:
Create the actual written document requested by the user.

USER REQUEST:
{request}

STRICT RULES:
1. Write the actual document, not a program.
2. Use natural human-readable language.
3. Include an appropriate title.
4. Organize content with headings and paragraphs.
5. Include useful details, explanations and examples.
6. Use bullet points when appropriate.
7. Do not output Python, JavaScript, HTML code or other source code.
8. Do not write instructions for creating a document.
9. Do not include explanations about your response.
10. Do not repeat sections.

OUTPUT:
Return only the complete document content in Markdown.
"""

    if extension == ".pptx":

        return f"""
You are Aarohi, a professional presentation creator.

USER REQUEST:
{request}

Create a presentation with approximately 6 to 10 slides.

Return ONLY valid JSON in this exact structure:

{{
  "title": "Presentation title",
  "subtitle": "Short subtitle",
  "slides": [
    {{
      "title": "Slide heading",
      "bullets": [
        "First key point",
        "Second key point",
        "Third key point"
      ],
      "notes": "Optional speaker notes"
    }}
  ]
}}

RULES:
- Create actual presentation content.
- Do not return Python or programming code.
- Each slide should have a clear purpose.
- Keep bullet points concise.
- Include an introduction and conclusion.
- Return valid JSON only.
"""

    if extension in SPREADSHEET_FORMATS:

        return f"""
You are Aarohi, a spreadsheet data creator.

USER REQUEST:
{request}

Create useful structured spreadsheet data.

Return ONLY CSV content.

RULES:
- First row must contain column headers.
- Separate columns with commas.
- Use double quotes around fields containing commas.
- Include realistic example data if the user did not provide data.
- Do not return Python code.
- Do not include Markdown code fences.
- Do not explain the CSV.
- Include multiple useful rows when appropriate.

CSV OUTPUT:
"""

    if extension in STRUCTURED_FORMATS:

        format_name = extension.replace(".", "").upper()

        return f"""
You are Aarohi, a structured data generator.

USER REQUEST:
{request}

Create valid {format_name} content.

RULES:
- Return only the requested structured data.
- Do not return Python or other programming code.
- Follow the correct syntax.
- Do not add explanations.
- Do not use Markdown code fences.
- Ensure the output is complete.

OUTPUT:
"""

    if extension in CODE_FORMATS:

        language = CODE_FORMATS[extension]

        return f"""
You are Aarohi, an expert {language} programmer.

USER REQUEST:
{request}

RULES:
- Write complete, functional {language} source code.
- Include necessary imports and dependencies.
- Use clear variable and function names.
- Include error handling where appropriate.
- Do not provide explanations outside the code.
- Do not leave placeholder implementations.
- Do not use Markdown code fences.
- Return only the complete source code.

SOURCE CODE:
"""

    return f"""
You are Aarohi, a general-purpose file content creator.

USER REQUEST:
{request}

Create the actual content requested.
Return only the finished content.
Do not generate a program unless programming was requested.
"""


# ============================================================
# OUTPUT CLEANING AND VALIDATION
# ============================================================

def remove_code_fences(content):

    content = content.strip()

    content = re.sub(
        r"^```[a-zA-Z0-9_+-]*\s*",
        "",
        content
    )

    content = re.sub(
        r"\s*```$",
        "",
        content
    )

    return content.strip()


def looks_like_code(content):

    indicators = [
        r"^\s*import\s+\w+",
        r"^\s*from\s+\w+\s+import",
        r"^\s*def\s+\w+\s*\(",
        r"^\s*class\s+\w+",
        r"^\s*if\s+__name__\s*==",
        r"^\s*with\s+open\s*\(",
        r"^\s*#include\s*<",
        r"^\s*function\s+\w+\s*\("
    ]

    matches = sum(
        bool(re.search(pattern, content, re.MULTILINE))
        for pattern in indicators
    )

    return matches >= 2


def remove_repeated_content(content):

    lines = content.splitlines()
    seen = set()
    cleaned = []

    for line in lines:
        normalized = line.strip()

        if normalized and normalized in seen:
            continue

        if normalized:
            seen.add(normalized)

        cleaned.append(line)

    return "\n".join(cleaned).strip()


def validate_content(content, extension):

    content = remove_code_fences(content)
    content = remove_repeated_content(content)

    if len(content.strip()) < 20:
        raise ValueError("The model returned too little content.")

    if extension in DOCUMENT_FORMATS and looks_like_code(content):
        raise ValueError(
            "The model returned source code instead of document content."
        )

    if extension in STRUCTURED_FORMATS:

        if extension == ".json":
            json.loads(content)

        elif extension == ".xml":
            ElementTree.fromstring(content)

    if extension == ".pptx":
        json.loads(content)

    return content


# ============================================================
# GENERATION WITH ONE REPAIR ATTEMPT
# ============================================================

def generate_content(model, request, extension, max_tokens):

    prompt = build_prompt(request, extension)

    print("[GENERATE] Creating content ...")

    content = model.generate(
        prompt,
        max_tokens=max_tokens
    )

    try:
        return validate_content(content, extension)

    except Exception as error:

        print(f"[VALIDATION] First output rejected: {error}")
        print("[RETRY] Asking model to correct its output ...")

        correction_prompt = f"""
Your previous output was invalid.

Original user request:
{request}

Required file format:
{extension}

Problem:
{error}

Generate the content again.

IMPORTANT:
- Follow the correct output format.
- Do not repeat the previous mistake.
- Do not generate source code for document requests.
- Return only the complete requested content.
"""

        repaired = model.generate(
            correction_prompt,
            max_tokens=max_tokens
        )

        return validate_content(repaired, extension)


# ============================================================
# MARKDOWN HELPERS
# ============================================================

def clean_inline(text):

    text = text.replace("&", "&amp;")
    text = text.replace("<", "&lt;")
    text = text.replace(">", "&gt;")

    text = re.sub(
        r"\*\*(.*?)\*\*",
        r"<b>\1</b>",
        text
    )

    text = re.sub(
        r"\*(.*?)\*",
        r"<i>\1</i>",
        text
    )

    return text


def markdown_to_plain(content):

    content = re.sub(r"^#{1,6}\s*", "", content, flags=re.MULTILINE)
    content = re.sub(r"\*\*(.*?)\*\*", r"\1", content)
    content = re.sub(r"\*(.*?)\*", r"\1", content)
    content = re.sub(r"`(.*?)`", r"\1", content)
    content = re.sub(r"^\s*[-*+]\s+", "• ", content, flags=re.MULTILINE)

    return content


# ============================================================
# PDF EXPORTER
# ============================================================

def export_pdf(content, output_path):

    try:
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
        from reportlab.lib.enums import TA_CENTER
        from reportlab.lib.units import mm
        from reportlab.platypus import (
            SimpleDocTemplate,
            Paragraph,
            Spacer,
            PageBreak
        )
    except ImportError:
        raise RuntimeError(
            "PDF support requires reportlab.\n"
            "Install: pip install reportlab"
        )

    styles = getSampleStyleSheet()

    styles.add(
        ParagraphStyle(
            name="DocumentTitle",
            parent=styles["Title"],
            fontSize=22,
            leading=28,
            alignment=TA_CENTER,
            spaceAfter=20
        )
    )

    styles.add(
        ParagraphStyle(
            name="SectionHeading",
            parent=styles["Heading2"],
            fontSize=15,
            leading=19,
            spaceBefore=14,
            spaceAfter=8
        )
    )

    document = SimpleDocTemplate(
        str(output_path),
        pagesize=A4,
        rightMargin=22 * mm,
        leftMargin=22 * mm,
        topMargin=20 * mm,
        bottomMargin=20 * mm
    )

    story = []
    first_heading = True

    for line in content.splitlines():

        line = line.strip()

        if not line:
            story.append(Spacer(1, 6))
            continue

        if line.startswith("# "):

            style = "DocumentTitle" if first_heading else "SectionHeading"

            story.append(
                Paragraph(
                    clean_inline(line[2:]),
                    styles[style]
                )
            )

            first_heading = False

        elif line.startswith("## ") or line.startswith("### "):

            heading = re.sub(r"^#{2,3}\s*", "", line)

            story.append(
                Paragraph(
                    clean_inline(heading),
                    styles["SectionHeading"]
                )
            )

        elif line.startswith(("- ", "* ", "+ ")):

            item = clean_inline(line[2:])

            story.append(
                Paragraph(
                    "&#8226; " + item,
                    styles["BodyText"]
                )
            )

        else:

            story.append(
                Paragraph(
                    clean_inline(line),
                    styles["BodyText"]
                )
            )

            story.append(Spacer(1, 5))

    document.build(story)


# ============================================================
# DOCX EXPORTER
# ============================================================

def export_docx(content, output_path):

    try:
        from docx import Document
    except ImportError:
        raise RuntimeError(
            "DOCX support requires python-docx.\n"
            "Install: pip install python-docx"
        )

    document = Document()

    document.add_heading(" ", level=0)

    for line in content.splitlines():

        line = line.strip()

        if not line:
            continue

        if line.startswith("# "):
            document.add_heading(line[2:], level=0)

        elif line.startswith("## "):
            document.add_heading(line[3:], level=1)

        elif line.startswith("### "):
            document.add_heading(line[4:], level=2)

        elif line.startswith(("- ", "* ", "+ ")):
            document.add_paragraph(
                line[2:],
                style="List Bullet"
            )

        elif re.match(r"^\d+\.\s+", line):
            document.add_paragraph(
                re.sub(r"^\d+\.\s+", "", line),
                style="List Number"
            )

        else:
            document.add_paragraph(
                markdown_to_plain(line)
            )

    document.save(output_path)


# ============================================================
# CSV / XLSX EXPORTER
# ============================================================

def parse_csv(content):

    reader = csv.reader(io.StringIO(content))

    rows = [
        row for row in reader
        if any(cell.strip() for cell in row)
    ]

    if not rows:
        raise ValueError("The model returned an empty spreadsheet.")

    return rows


def export_csv(content, output_path):

    rows = parse_csv(content)

    with open(
        output_path,
        "w",
        newline="",
        encoding="utf-8-sig"
    ) as file:

        writer = csv.writer(file)
        writer.writerows(rows)


def export_xlsx(content, output_path):

    try:
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill, Alignment
        from openpyxl.utils import get_column_letter
    except ImportError:
        raise RuntimeError(
            "XLSX support requires openpyxl.\n"
            "Install: pip install openpyxl"
        )

    rows = parse_csv(content)

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Aarohi Data"

    for row in rows:
        sheet.append(row)

    for cell in sheet[1]:

        cell.font = Font(
            bold=True,
            color="FFFFFF"
        )

        cell.fill = PatternFill(
            fill_type="solid",
            fgColor="243B64"
        )

        cell.alignment = Alignment(
            horizontal="center"
        )

    for column in sheet.columns:

        max_length = 0
        column_index = column[0].column

        for cell in column:

            value = str(cell.value or "")
            max_length = max(max_length, len(value))

        sheet.column_dimensions[
            get_column_letter(column_index)
        ].width = min(max_length + 4, 45)

    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions

    workbook.save(output_path)


# ============================================================
# POWERPOINT EXPORTER
# ============================================================

def export_pptx(content, output_path):

    try:
        from pptx import Presentation
        from pptx.util import Inches, Pt
        from pptx.dml.color import RGBColor
    except ImportError:
        raise RuntimeError(
            "PPTX support requires python-pptx.\n"
            "Install: pip install python-pptx"
        )

    data = json.loads(content)

    presentation = Presentation()
    presentation.slide_width = Inches(13.333)
    presentation.slide_height = Inches(7.5)

    title = data.get("title", "Aarohi Presentation")
    subtitle = data.get("subtitle", "")

    # Title slide
    slide = presentation.slides.add_slide(
        presentation.slide_layouts[0]
    )

    slide.shapes.title.text = title

    if slide.placeholders:
        try:
            slide.placeholders[1].text = subtitle
        except (KeyError, IndexError):
            pass

    # Content slides
    for item in data.get("slides", []):

        slide = presentation.slides.add_slide(
            presentation.slide_layouts[1]
        )

        slide.shapes.title.text = item.get(
            "title",
            "Untitled Slide"
        )

        body = slide.placeholders[1].text_frame
        body.clear()

        bullets = item.get("bullets", [])

        for index, bullet in enumerate(bullets):

            paragraph = (
                body.paragraphs[0]
                if index == 0
                else body.add_paragraph()
            )

            paragraph.text = str(bullet)
            paragraph.level = 0
            paragraph.font.size = Pt(23)

        notes = item.get("notes")

        if notes:
            try:
                slide.notes_slide.notes_text_frame.text = notes
            except Exception:
                pass

    presentation.save(output_path)


# ============================================================
# GENERAL EXPORTER
# ============================================================

def export_file(content, output_path):

    extension = output_path.suffix.lower()

    if extension == ".pdf":
        export_pdf(content, output_path)

    elif extension == ".docx":
        export_docx(content, output_path)

    elif extension == ".xlsx":
        export_xlsx(content, output_path)

    elif extension == ".csv":
        export_csv(content, output_path)

    elif extension == ".pptx":
        export_pptx(content, output_path)

    elif extension == ".json":
        json.loads(content)
        output_path.write_text(content, encoding="utf-8")

    elif extension == ".xml":
        ElementTree.fromstring(content)
        output_path.write_text(content, encoding="utf-8")

    elif extension in {".yaml", ".yml"}:
        try:
            import yaml
            yaml.safe_load(content)
        except ImportError:
            print("[WARNING] PyYAML not installed. Syntax not checked.")

        output_path.write_text(content, encoding="utf-8")

    elif extension == ".toml":
        try:
            import tomllib
            tomllib.loads(content)
        except ImportError:
            print("[WARNING] TOML validation unavailable.")
        except Exception:
            raise

        output_path.write_text(content, encoding="utf-8")

    elif extension in CODE_FORMATS:
        output_path.write_text(content, encoding="utf-8")

    elif extension == ".md":
        output_path.write_text(content, encoding="utf-8")

    elif extension == ".html":
        output_path.write_text(content, encoding="utf-8")

    elif extension == ".txt":
        output_path.write_text(
            markdown_to_plain(content),
            encoding="utf-8"
        )

    elif extension == ".rtf":
        plain = markdown_to_plain(content)
        escaped = plain.replace("\\", "\\\\")
        escaped = escaped.replace("{", "\\{").replace("}", "\\}")
        escaped = escaped.replace("\n", "\\par\n")

        rtf = (
            r"{\rtf1\ansi\deff0 "
            + escaped
            + "}"
        )

        output_path.write_text(rtf, encoding="utf-8")

    else:
        raise ValueError(
            f"Unsupported output format: {extension}"
        )


# ============================================================
# MAIN APPLICATION
# ============================================================

def main():

    parser = argparse.ArgumentParser(
        description="Aarohi Universal Creator"
    )

    parser.add_argument(
        "request",
        help="Describe the file you want Aarohi to create."
    )

    parser.add_argument(
        "--out",
        required=True,
        help="Output filename, including extension."
    )

    parser.add_argument(
        "--context",
        type=int,
        default=DEFAULT_CONTEXT
    )

    parser.add_argument(
        "--tokens",
        type=int,
        default=DEFAULT_TOKENS
    )

    args = parser.parse_args()

    output_path = Path(args.out)

    if not output_path.is_absolute():
        output_path = OUTPUT_DIR / output_path

    output_path.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    extension = output_path.suffix.lower()

    supported = (
        DOCUMENT_FORMATS
        | SPREADSHEET_FORMATS
        | PRESENTATION_FORMATS
        | STRUCTURED_FORMATS
        | set(CODE_FORMATS.keys())
    )

    if extension not in supported:
        print(f"[ERROR] Unsupported format: {extension}")
        print("[SUPPORTED]", ", ".join(sorted(supported)))
        sys.exit(1)

    try:

        model = AarohiModel(
            MODEL_PATH,
            context=args.context
        )

        content = generate_content(
            model,
            args.request,
            extension,
            args.tokens
        )

        print("[EXPORT] Writing file ...")

        export_file(
            content,
            output_path
        )

        print("\n====================================")
        print(" AAROHI UNIVERSAL CREATOR")
        print("====================================")
        print("[SUCCESS] File created.")
        print(f"[FILE] {output_path.resolve()}")
        print(f"[SIZE] {output_path.stat().st_size:,} bytes")
        print(f"[TIME] {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        print("====================================\n")

    except Exception as error:

        print(f"\n[ERROR] {error}")
        sys.exit(1)


if __name__ == "__main__":
    main()
