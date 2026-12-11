
import os
import pymupdf
from docx import Document
import pandas as pd


def read_document(file_path):
    if not os.path.isfile(file_path):
        return "Error: File not found."

    extension = os.path.splitext(file_path)[1].lower()

    try:
        if extension == ".pdf":
            with pymupdf.open(file_path) as pdf:
                return "\n".join(page.get_text() for page in pdf)

        elif extension == ".docx":
            doc = Document(file_path)
            content = [p.text for p in doc.paragraphs]

            for table in doc.tables:
                for row in table.rows:
                    content.append(" | ".join(cell.text for cell in row.cells))

            return "\n".join(content)

        elif extension == ".txt":
            with open(file_path, "r", encoding="utf-8-sig") as file:
                return file.read()

        elif extension == ".csv":
            df = pd.read_csv(file_path)
            return df.to_string(index=False)

        elif extension == ".xlsx":
            sheets = pd.read_excel(file_path, sheet_name=None)
            content = []

            for sheet_name, df in sheets.items():
                content.append(f"\nSheet: {sheet_name}")
                content.append(df.to_string(index=False))

            return "\n".join(content)

        else:
            return "Error: Unsupported file format."

    except Exception as error:
        return f"Document reading error: {error}"
