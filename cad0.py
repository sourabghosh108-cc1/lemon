import time
from pathlib import Path

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

BASE = Path(r"C:\Users\ACER\Downloads\sh\cad0")
MODEL = BASE / "model_q4.onnx"
TOKENIZER_FILE = BASE / "tokenizer.json"
OUTPUT = Path(__file__).resolve().parent / "generated"
OUTPUT.mkdir(exist_ok=True)

if not MODEL.is_file():
    raise FileNotFoundError(f"Model not found: {MODEL}")

if not TOKENIZER_FILE.is_file():
    raise FileNotFoundError(f"Tokenizer not found: {TOKENIZER_FILE}")

print("Loading tokenizer...")
tokenizer = Tokenizer.from_file(str(TOKENIZER_FILE))

print("Loading CAD0 ONNX model on CPU...")
options = ort.SessionOptions()
options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL

session = ort.InferenceSession(
    str(MODEL),
    sess_options=options,
    providers=["CPUExecutionProvider"]
)

inputs = {x.name for x in session.get_inputs()}
outputs = [x.name for x in session.get_outputs()]

if "logits" not in outputs:
    raise RuntimeError("Model has no logits output.")

cache_names = sorted(
    [n for n in inputs if n.startswith("past_key_values.")],
    key=lambda x: (int(x.split(".")[1]), x.split(".")[2])
)

if not cache_names:
    raise RuntimeError("No KV cache inputs found.")

eos_ids = {
    token_id for token in (
        "<|im_end|>",
        "<|endoftext|>"
    )
    if (token_id := tokenizer.token_to_id(token)) is not None
}

print("\nCAD0 MINI READY")
print("CPU provider:", session.get_providers())
print("Transformer layers:", len(cache_names) // 2)


def generate(prompt, max_tokens=128):
    formatted = (
        "<|im_start|>user\n"
        "Generate Compact IR for this mechanical CAD design. "
        "Return only the design representation.\n\n"
        + prompt
        + "\n<|im_end|>\n<|im_start|>assistant\n"
    )

    ids = tokenizer.encode(formatted).ids
    if not ids:
        raise ValueError("Empty tokenized prompt.")

    current = np.array([ids], dtype=np.int64)
    past_length = 0

    caches = {
        name: np.zeros((1, 2, 0, 64), dtype=np.float32)
        for name in cache_names
    }

    generated = []
    start = time.time()

    for step in range(max_tokens):
        length = current.shape[1]

        positions = np.arange(
            past_length,
            past_length + length,
            dtype=np.int64
        ).reshape(1, -1)

        mask = np.ones(
            (1, past_length + length),
            dtype=np.int64
        )

        feed = {
            "input_ids": current,
            "attention_mask": mask,
            "position_ids": positions,
            **caches
        }

        result = session.run(outputs, feed)
        result = dict(zip(outputs, result))

        logits = result["logits"][0, -1]
        next_id = int(np.argmax(logits))

        if next_id in eos_ids:
            break

        generated.append(next_id)

        caches = {
            name: result[
                "present." + name[len("past_key_values."):]
            ]
            for name in cache_names
        }

        past_length += length
        current = np.array([[next_id]], dtype=np.int64)

        if (step + 1) % 10 == 0:
            print(f"Generated {step + 1}/{max_tokens} tokens...")

    print(f"Generation time: {time.time() - start:.1f}s")

    return tokenizer.decode(
        generated,
        skip_special_tokens=True
    ).strip()


def main():
    print("\nDescribe your mechanical design.")
    print("Type exit to quit.\n")

    while True:
        try:
            prompt = input("CAD0 > ").strip()

            if prompt.lower() in ("exit", "quit"):
                break

            if not prompt:
                continue

            print("\nGenerating...\n")
            result = generate(prompt)

            print("\n========== CAD0 OUTPUT ==========\n")
            print(result)
            print("\n=================================\n")

            if result:
                filename = time.strftime("design_%Y%m%d_%H%M%S")
                path = OUTPUT / f"{filename}.ir"
                path.write_text(result, encoding="utf-8")
                print("Saved:", path)

        except KeyboardInterrupt:
            print("\nStopped.")
            break
        except Exception as error:
            print("ERROR:", error)


if __name__ == "__main__":
    main()
