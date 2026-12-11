from llama_cpp import Llama
from document_reader import read_document
import os
import sys

APP_NAME = "Shrishti AI"
MODEL_NAME = "Lemon Text Model"

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
MODEL_PATH = os.path.join(BASE_DIR, "LemonTextModel.gguf")

CONTEXT_SIZE = 2048
MAX_TOKENS = 512
TEMPERATURE = 0.7

print("=" * 50)
print("                 SHRISHTI AI")
print("              Powered by Lemon")
print("=" * 50)

if not os.path.isfile(MODEL_PATH):
    print("\nERROR: LemonTextModel.gguf was not found.")
    print("Expected location:", MODEL_PATH)
    sys.exit(1)

print("\nLoading Lemon Text Model. Please wait...")

try:
    llm = Llama(
        model_path=MODEL_PATH,
        n_ctx=CONTEXT_SIZE,
        n_threads=max(2, (os.cpu_count() or 4) - 1),
        n_gpu_layers=0,
        verbose=False
    )
except Exception as error:
    print("\nModel loading failed:", error)
    sys.exit(1)

messages = [{
    "role": "system",
    "content": (
        "You are Shrishti AI, powered by Lemon. "
        "You are a helpful, intelligent and reliable AI assistant. "
        "Answer clearly, accurately and naturally. "
        "Do not invent facts. Admit when you do not know something."
    )
}]

def ask_model(prompt):
    messages.append({"role": "user", "content": prompt})

    print("\nShrishti: ", end="", flush=True)
    answer = ""

    stream = llm.create_chat_completion(
        messages=messages,
        max_tokens=MAX_TOKENS,
        temperature=TEMPERATURE,
        stream=True
    )

    for chunk in stream:
        token = chunk["choices"][0]["delta"].get("content", "")
        if token:
            print(token, end="", flush=True)
            answer += token

    print()
    messages.append({"role": "assistant", "content": answer})

    if len(messages) > 11:
        messages[:] = [messages[0]] + messages[-10:]

print("\nShrishti AI is ready!")
print("Model: Lemon Text Model")
print("Mode: Local inference")
print("\nCommands:")
print("/file <path> - Analyse PDF, DOCX, TXT, CSV or XLSX")
print("/clear       - Clear conversation")
print("/exit        - Exit Shrishti AI")
print("=" * 50)

while True:
    try:
        user_input = input("\nYou: ").strip()

        if user_input.lower() in ["/exit", "exit", "quit"]:
            print("\nShrishti: Goodbye!")
            break

        if user_input.lower() == "/clear":
            messages[:] = [messages[0]]
            print("Conversation cleared.")
            continue

        if user_input.lower().startswith("/file "):
            file_path = user_input[6:].strip().strip('"')

            print("\nReading document...")
            document_text = read_document(file_path)

            if document_text.startswith(("Error:", "Document reading error:")):
                print(document_text)
                continue

            if not document_text.strip():
                print("No readable text found.")
                continue

            print("\nDocument extracted successfully.")
            print("Sending document to Lemon...")

            prompt = (
                "Analyse the following document using its actual contents. "
                "Do not invent information.\n\nDOCUMENT CONTENT:\n"
                + document_text
            )
            ask_model(prompt)
            continue

        if user_input:
            ask_model(user_input)

    except KeyboardInterrupt:
        print("\nUse /exit to close Shrishti AI.")

    except Exception as error:
        print("\nError:", error)
