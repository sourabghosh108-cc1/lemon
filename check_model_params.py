from pathlib import Path
from gguf import GGUFReader
import math

ROOT = Path(__file__).parent

models = list(ROOT.rglob("*.gguf"))

print("\n========== AAROHI MODEL PARAMETER INVENTORY ==========\n")

total_params = 0

for path in models:
    try:
        reader = GGUFReader(str(path))

        params = sum(
            math.prod(int(x) for x in tensor.shape)
            for tensor in reader.tensors
        )

        total_params += params

        print(f"MODEL: {path.relative_to(ROOT)}")
        print(f"PARAMETERS: {params:,}")
        print(f"SIZE: {path.stat().st_size / (1024**3):.3f} GB")
        print(f"BILLION PARAMETERS: {params / 1e9:.4f}B")
        print("-" * 55)

    except Exception as e:
        print(f"FAILED: {path.name}")
        print(f"REASON: {e}")
        print("-" * 55)

print("\n========== TOTAL ==========")
print(f"Total stored tensor parameters: {total_params:,}")
print(f"Total: {total_params / 1e9:.4f}B")
print("==============================================")
