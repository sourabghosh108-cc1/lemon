import onnxruntime as ort

session = ort.InferenceSession(
    "../model_q4.onnx",
    providers=["CPUExecutionProvider"]
)

print("\nMODEL LOADED SUCCESSFULLY")

print("\nINPUTS:")
for item in session.get_inputs():
    print(item.name, item.shape, item.type)

print("\nOUTPUTS:")
for item in session.get_outputs():
    print(item.name, item.shape, item.type)

print("\nPROVIDERS:", session.get_providers())
