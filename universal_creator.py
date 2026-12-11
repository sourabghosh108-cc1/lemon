#!/usr/bin/env python3
"""
Aarohi Universal Creator
Generates source-code and text-based files with LemonTextModel.gguf, then
exports supported office/document formats using Python libraries.

This script does NOT execute generated programs.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
import textwrap
import zipfile
from pathlib import Path
from typing import Optional

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_MODEL = BASE_DIR / "LemonTextModel.gguf"
DEFAULT_OUTPUT = BASE_DIR / "Aarohi_Created_Files"

CODE_EXTENSIONS = {
    ".py", ".cpp", ".cc", ".cxx", ".c", ".h", ".hpp", ".java", ".js",
    ".jsx", ".ts", ".tsx", ".html", ".htm", ".css", ".scss", ".php",
    ".go", ".rs", ".cs", ".swift", ".kt", ".kts", ".rb", ".lua",
    ".r", ".sql", ".sh", ".bash", ".ps1", ".bat", ".cmd", ".yaml",
    ".yml", ".toml", ".ini", ".cfg", ".conf", ".xml", ".json", ".md",
    ".txt", ".csv", ".tsv", ".tex", ".pl", ".dart", ".vue", ".svelte",
}

TEXT_EXTENSIONS = CODE_EXTENSIONS | {
    ".rst", ".log", ".env.example", ".gitignore", ".dockerignore",
    ".makefile", ".mk", ".properties",
}

FORMAT_HINTS = {
    ".py": "Python 3 source code",
    ".cpp": "C++ source code",
    ".c": "C source code",
    ".h": "C/C++ header",
    ".hpp": "C++ header",
    ".java": "Java source code",
    ".js": "JavaScript source code",
    ".ts": "TypeScript source code",
    ".html": "HTML5 document",
    ".css": "CSS stylesheet",
    ".sql": "SQL script",
    ".json": "valid JSON",
    ".xml": "valid XML",
    ".yaml": "valid YAML",
    ".yml": "valid YAML",
    ".toml": "valid TOML",
    ".md": "Markdown document",
    ".txt": "plain text",
}


def clean_model_output(value: str) -> str:
    value = value.strip()
    # Remove a single outer Markdown code fence when the model adds one.
    match = re.fullmatch(
        r"```(?:[A-Za-z0-9_+.-]+)?\s*\n?(.*?)\n?```",
        value,
        flags=re.DOTALL,
    )
    if match:
        value = match.group(1).strip()
    return value


class TextModel:
    """LemonTextModel backend using llama-cpp-python."""

    def __init__(self, model_path: Path, n_ctx: int, n_threads: int,
                 n_gpu_layers: int, verbose: bool = False):
        try:
            from llama_cpp import Llama
        except ImportError as exc:
            raise RuntimeError(
                "llama-cpp-python is not installed in this Python environment.\n"
                "Install it with: python -m pip install llama-cpp-python\n"
                "If you already use LemonRuntime.exe, see the runtime integration "
                "note printed by --help; its command-line interface must be known "
                "before it can be called safely."
            ) from exc

        if not model_path.is_file():
            raise FileNotFoundError(f"Model file not found: {model_path}")

        print(f"[MODEL] Loading {model_path.name} ...")
        self.llm = Llama(
            model_path=str(model_path),
            n_ctx=n_ctx,
            n_threads=n_threads or max(1, (os.cpu_count() or 4) - 1),
            n_gpu_layers=n_gpu_layers,
            verbose=verbose,
        )
        print("[MODEL] Ready.")

    def generate(self, prompt: str, max_tokens: int,
                 temperature: float) -> str:
        # A plain completion prompt is used to avoid assuming a chat template.
        full_prompt = (
            "You are Aarohi, a precise file and software creator.\n"
            "Follow the user's requirements. Return ONLY the complete contents "
            "of the requested file. Do not add explanations, introductions, "
            "Markdown fences, or commentary unless they are part of the file.\n\n"
            f"REQUEST:\n{prompt}\n\n"
            "FILE CONTENT:\n"
        )
        result = self.llm(
            full_prompt,
            max_tokens=max_tokens,
            temperature=temperature,
            top_p=0.9,
            repeat_penalty=1.08,
            stop=["\n\nREQUEST:", "\n\nUser:"],
        )
        return clean_model_output(result["choices"][0]["text"])


def ask_for_content(model: TextModel, request: str, extension: str,
                    max_tokens: int, temperature: float) -> str:
    kind = FORMAT_HINTS.get(extension.lower(), f"{extension} file")
    prompt = (
        f"Create a complete {kind} with the following requirements:\n"
        f"{request}\n\n"
        "Requirements:\n"
        "- Return only file contents.\n"
        "- Do not use Markdown code fences around source code.\n"
        "- Make the result complete and internally consistent.\n"
        "- For code, include necessary imports and a clear entry point where appropriate.\n"
        "- Do not claim that code has been run or tested."
    )
    return model.generate(prompt, max_tokens=max_tokens, temperature=temperature)


def export_docx(content: str, destination: Path) -> None:
    from docx import Document
    from docx.shared import Inches, Pt

    doc = Document()
    section = doc.sections[0]
    section.top_margin = Inches(0.75)
    section.bottom_margin = Inches(0.75)

    for line in content.splitlines():
        stripped = line.strip()
        if not stripped:
            doc.add_paragraph()
        elif stripped.startswith("# "):
            doc.add_heading(stripped[2:], level=1)
        elif stripped.startswith("## "):
            doc.add_heading(stripped[3:], level=2)
        elif stripped.startswith("### "):
            doc.add_heading(stripped[4:], level=3)
        elif stripped.startswith(("- ", "* ")):
            doc.add_paragraph(stripped[2:], style="List Bullet")
        elif re.match(r"^\d+[.)]\s+", stripped):
            doc.add_paragraph(re.sub(r"^\d+[.)]\s+", "", stripped),
                              style="List Number")
        else:
            p = doc.add_paragraph(stripped)
            for run in p.runs:
                run.font.size = Pt(10.5)
    doc.save(destination)


def export_pdf(content: str, destination: Path) -> None:
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.enums import TA_LEFT
    from reportlab.lib.units import mm
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer
    from xml.sax.saxutils import escape

    styles = getSampleStyleSheet()
    body = ParagraphStyle(
        "AarohiBody", parent=styles["BodyText"], fontName="Helvetica",
        fontSize=9.5, leading=14, alignment=TA_LEFT, spaceAfter=5,
    )
    story = []
    for line in content.splitlines():
        stripped = line.strip()
        if not stripped:
            story.append(Spacer(1, 3 * mm))
        elif stripped.startswith("# "):
            story.append(Paragraph(escape(stripped[2:]), styles["Title"]))
        elif stripped.startswith("## "):
            story.append(Paragraph(escape(stripped[3:]), styles["Heading2"]))
        elif stripped.startswith("### "):
            story.append(Paragraph(escape(stripped[4:]), styles["Heading3"]))
        else:
            story.append(Paragraph(escape(stripped).replace("  ", "&nbsp;&nbsp;"), body))
    doc = SimpleDocTemplate(
        str(destination), pagesize=A4,
        rightMargin=18 * mm, leftMargin=18 * mm,
        topMargin=18 * mm, bottomMargin=18 * mm,
    )
    doc.build(story)


def export_xlsx(content: str, destination: Path) -> None:
    import csv
    from io import StringIO
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter

    rows = list(csv.reader(StringIO(content)))
    if not rows:
        rows = [["Generated by Aarohi"]]
    wb = Workbook()
    ws = wb.active
    ws.title = "Generated Data"
    for row in rows:
        ws.append(row)
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="263B5E")
    for col in ws.columns:
        max_len = max((len(str(c.value or "")) for c in col), default=10)
        ws.column_dimensions[get_column_letter(col[0].column)].width = min(max(max_len + 2, 12), 48)
    ws.freeze_panes = "A2"
    wb.save(destination)


def export_pptx(content: str, destination: Path) -> None:
    from pptx import Presentation
    from pptx.util import Inches, Pt

    prs = Presentation()
    slides = []
    current_title = "Aarohi Presentation"
    current_body = []

    def flush():
        nonlocal current_title, current_body
        layout = prs.slide_layouts[1]
        slide = prs.slides.add_slide(layout)
        slide.shapes.title.text = current_title[:200]
        frame = slide.placeholders[1].text_frame
        frame.clear()
        if current_body:
            frame.paragraphs[0].text = current_body[0][:1000]
            for text in current_body[1:]:
                p = frame.add_paragraph()
                p.text = text[:1000]
                p.level = 0
        current_title, current_body = "Next", []

    for line in content.splitlines():
        line = line.strip()
        if not line:
            continue
        if line.startswith("# "):
            if current_body or current_title != "Aarohi Presentation":
                flush()
            current_title = line[2:]
        elif line.startswith("## "):
            if current_body:
                flush()
            current_title = line[3:]
        else:
            current_body.append(line.lstrip("-* ")[:1000])
    if current_body or not prs.slides:
        flush()
    prs.save(destination)


def validate_json(content: str) -> None:
    import json
    json.loads(content)


def validate_xml(content: str) -> None:
    import xml.etree.ElementTree as ET
    ET.fromstring(content)


def write_output(content: str, destination: Path) -> None:
    ext = destination.suffix.lower()
    destination.parent.mkdir(parents=True, exist_ok=True)

    if ext == ".docx":
        export_docx(content, destination)
    elif ext == ".pdf":
        export_pdf(content, destination)
    elif ext == ".xlsx":
        export_xlsx(content, destination)
    elif ext == ".pptx":
        export_pptx(content, destination)
    else:
        if ext == ".json":
            validate_json(content)
        elif ext == ".xml":
            validate_xml(content)
        destination.write_text(content.rstrip() + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Generate files with LemonTextModel.gguf and export them locally.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=textwrap.dedent("""\
        Examples:
          python universal_creator.py "Create a Python calculator" --out calculator.py
          python universal_creator.py "Write a report about solar energy" --out solar_report.pdf
          python universal_creator.py "Create a project README" --out README.md
          python universal_creator.py "Create a CSV of 20 sample books" --out books.csv

        Supported direct exporters: .pdf .docx .xlsx .pptx
        Other text/code extensions are written as UTF-8 text.
        Image/audio/video/3D and proprietary binary formats need dedicated generators.
        """),
    )
    parser.add_argument("request", nargs="?", help="What file should Aarohi create?")
    parser.add_argument("--model", default=str(DEFAULT_MODEL), help="Path to GGUF model")
    parser.add_argument("--out", help="Output filename, e.g. app.py or report.pdf")
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT), help="Default output folder")
    parser.add_argument("--max-tokens", type=int, default=2048)
    parser.add_argument("--temperature", type=float, default=0.25)
    parser.add_argument("--n-ctx", type=int, default=4096)
    parser.add_argument("--threads", type=int, default=0)
    parser.add_argument("--gpu-layers", type=int, default=0,
                        help="0 means CPU-only; increase only if your llama.cpp build supports GPU")
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()

    if not args.request:
        parser.print_help()
        return 0
    if not args.out:
        parser.error("Please specify --out with a filename and extension.")
    if args.max_tokens < 64 or args.max_tokens > 32768:
        parser.error("--max-tokens must be between 64 and 32768.")

    output_dir = Path(args.output_dir).expanduser().resolve()
    requested_path = Path(args.out).expanduser()
    destination = requested_path.resolve() if requested_path.is_absolute() else (output_dir / requested_path).resolve()

    # Prevent accidental path traversal outside the chosen output folder unless an absolute path was explicit.
    if not requested_path.is_absolute():
        try:
            destination.relative_to(output_dir)
        except ValueError:
            parser.error("Output path must stay inside --output-dir.")

    ext = destination.suffix.lower()
    if not ext:
        parser.error("Output filename must include an extension, e.g. .py or .pdf.")

    try:
        model = TextModel(
            model_path=Path(args.model).expanduser().resolve(),
            n_ctx=args.n_ctx,
            n_threads=args.threads,
            n_gpu_layers=args.gpu_layers,
            verbose=args.verbose,
        )
        print(f"[GENERATE] Creating {destination.name} ...")
        content = ask_for_content(
            model, args.request, ext, args.max_tokens, args.temperature
        )
        if not content.strip():
            raise RuntimeError("The model returned empty content. Try a more specific request.")
        write_output(content, destination)
        print(f"[DONE] Saved: {destination}")
        print(f"[SIZE] {destination.stat().st_size:,} bytes")
        if ext in {".py", ".cpp", ".c", ".js", ".html", ".css", ".java", ".sh", ".ps1", ".bat"}:
            print("[SAFETY] Generated source was saved but NOT executed.")
        return 0
    except Exception as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
