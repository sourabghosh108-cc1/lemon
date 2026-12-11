import struct

p = "Lemonltxv-2b-0.9.6-distilled-04-25-Q3_K_M.gguf"
f = open(p, "rb")

def read(n):
    b = f.read(n)
    if len(b) != n:
        raise EOFError("Unexpected end of file")
    return b

def u32():
    return struct.unpack("<I", read(4))[0]

def u64():
    return struct.unpack("<Q", read(8))[0]

def string():
    n = u64()
    return read(n).decode("utf-8", errors="replace")

def value(t):
    sizes = {0:1, 1:1, 2:2, 3:2, 4:4, 5:4, 6:4, 7:1, 10:8, 11:8, 12:8}
    if t == 8:
        return string()
    if t == 9:
        subtype, count = u32(), u64()
        return [value(subtype) for _ in range(count)]
    if t in sizes:
        b = read(sizes[t])
        return struct.unpack({0:"<B",1:"<b",2:"<H",3:"<h",4:"<I",5:"<i",6:"<f",7:"<?",10:"<Q",11:"<q",12:"<d"}[t], b)[0]
    raise ValueError("Unknown GGUF metadata type: " + str(t))

magic = read(4)
if magic != b"GGUF":
    raise ValueError("Not a GGUF file")

version, tensors, metadata = u32(), u64(), u64()
print("GGUF version:", version)
print("Tensor count:", tensors)
print("Metadata count:", metadata)

for _ in range(metadata):
    key = string()
    v = value(u32())
    if any(x in key.lower() for x in ("architecture", "name", "type", "version")):
        print(key, "=", v)

print("\nFirst 30 tensor names:")
for i in range(min(tensors, 30)):
    name = string()
    dims = u32()
    shape = [u64() for _ in range(dims)]
    tensor_type = u32()
    offset = u64()
    print(name, shape, "type:", tensor_type)

f.close()
