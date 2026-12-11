#!/usr/bin/env python3
"""
irtool.py - standalone .ir interpreter for the terminal (PowerShell / cmd / bash).

USAGE
  python irtool.py design.ir                  -> design.stl + design.png
  python irtool.py a.ir b.ir C:\\designs        -> several files and/or whole folders
  python irtool.py "C:\\designs\\*.ir"          -> wildcards work (even in PowerShell)
  python irtool.py                            -> interactive: paste a path, press Enter, repeat
OPTIONS
  --blend        also make a .blend (uses bpy or Blender if installed, else writes a helper script)
  --obj / --glb  also export OBJ / GLB
  --out DIR      write outputs to DIR instead of next to each .ir
  --show         open an interactive preview window
  --no-png       skip the preview image
  -r             search folders recursively

IR FORMAT (inferred; each valid line creates object number 0,1,2,... and later lines refer to it by index)
  D x y z    box (x,y,z)             C x y z   elliptic cylinder (diam x, diam y, height z)
  Y r h      cylinder radius r, h    T i x y z translate object i by (x,y,z)
  U a b      union a+b               D a b     difference a-b
Junk lines (e.g. <|fim_pad|>) and truncated/invalid lines are skipped with a warning.
The result is the LAST object.
"""
import sys, os, re, glob, shutil, subprocess

def _deps():
    try:
        import numpy, trimesh, manifold3d, matplotlib  # noqa
    except ImportError:
        print("Installing dependencies (one time)...")
        subprocess.check_call([sys.executable, "-m", "pip", "install", "-q",
                               "numpy", "trimesh", "manifold3d", "matplotlib"])
_deps()
import numpy as np, trimesh, matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from mpl_toolkits.mplot3d.art3d import Poly3DCollection

NUM = r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?"
ARITY = {"D": (2, 3), "C": (3,), "Y": (2,), "T": (4,), "U": (2,)}

# ---------------------------------------------------------------- parse / build
def parse(path):
    ops, warns = [], []
    with open(path, encoding="utf-8", errors="replace") as f:
        lines = f.read().splitlines()
    for no, ln in enumerate(lines, 1):
        t = ln.split()
        if not t:
            continue
        ok = (t[0] in ARITY and len(t) - 1 in ARITY[t[0]]
              and all(re.fullmatch(NUM, a) for a in t[1:]))
        if ok:
            ops.append((t[0], [float(a) for a in t[1:]], no))
        else:
            warns.append(f"line {no} skipped: {ln.strip()[:60]!r}")
    return ops, warns

def build(ops):
    objs = []
    def ref(i, no):
        i = int(i)
        if not 0 <= i < len(objs):
            raise ValueError(f"line {no}: refers to object {i}, which doesn't exist yet")
        return objs[i]
    for op, a, no in ops:
        if op == "D" and len(a) == 3:
            m = trimesh.creation.box(a)
        elif op == "D":
            m = ref(a[0], no).difference(ref(a[1], no), engine="manifold")
        elif op == "C":
            m = trimesh.creation.cylinder(radius=0.5, height=a[2], sections=64)
            m.apply_scale([a[0], a[1], 1])
        elif op == "Y":
            m = trimesh.creation.cylinder(radius=a[0], height=a[1], sections=48)
        elif op == "T":
            m = ref(a[0], no).copy(); m.apply_translation(a[1:])
        elif op == "U":
            m = ref(a[0], no).union(ref(a[1], no), engine="manifold")
        objs.append(m)
    if not objs:
        raise ValueError("no valid operations found")
    return objs[-1]

# ---------------------------------------------------------------- outputs
def render_png(mesh, out, title=""):
    tris = mesh.triangles
    n = mesh.face_normals
    light = np.array([0.4, -0.5, 0.8]); light /= np.linalg.norm(light)
    shade = 0.35 + 0.65 * np.clip(n @ light, 0, 1)
    cols = np.outer(shade, [0.42, 0.66, 0.86]); cols = np.clip(cols, 0, 1)
    fig = plt.figure(figsize=(7, 7)); ax = fig.add_subplot(111, projection="3d")
    ax.add_collection3d(Poly3DCollection(tris, facecolors=cols, edgecolor="none"))
    lo, hi = mesh.bounds; c = (lo + hi) / 2; r = (hi - lo).max() / 2
    ax.set_xlim(c[0] - r, c[0] + r); ax.set_ylim(c[1] - r, c[1] + r); ax.set_zlim(c[2] - r, c[2] + r)
    ax.set_box_aspect((1, 1, 1)); ax.view_init(elev=22, azim=-55)
    ax.set_xlabel("X"); ax.set_ylabel("Y"); ax.set_zlabel("Z"); ax.set_title(title)
    return fig

def make_blend(stl, blend):
    """Return a short status string."""
    code = ("import bpy\nbpy.ops.wm.read_factory_settings(use_empty=True)\n"
            f"bpy.ops.wm.stl_import(filepath=r'{stl}') if hasattr(bpy.ops.wm,'stl_import') "
            f"else bpy.ops.import_mesh.stl(filepath=r'{stl}')\n"
            f"bpy.ops.wm.save_as_mainfile(filepath=r'{blend}')\n")
    try:
        import bpy  # noqa  (pip install bpy)
        exec(code, {}); return "blend via bpy"
    except ImportError:
        pass
    exe = shutil.which("blender")
    if not exe:
        for p in glob.glob(r"C:\Program Files\Blender Foundation\Blender*\blender.exe") + \
                 glob.glob("/Applications/Blender.app/Contents/MacOS/Blender") + \
                 glob.glob("/usr/bin/blender"):
            exe = p; break
    if exe:
        r = subprocess.run([exe, "--background", "--python-expr", code], capture_output=True, text=True)
        if os.path.exists(blend): return "blend via Blender"
        return "Blender failed: " + (r.stderr or r.stdout)[-200:]
    helper = blend[:-6] + "_to_blend.py"
    open(helper, "w").write(code)
    return (f"Blender not found; wrote {os.path.basename(helper)} "
            f"(run: blender --background --python \"{helper}\"), or `pip install bpy`")

def process(path, opts):
    base = os.path.splitext(os.path.basename(path))[0]
    outdir = opts["out"] or os.path.dirname(os.path.abspath(path))
    os.makedirs(outdir, exist_ok=True)
    stem = os.path.join(outdir, base)
    ops, warns = parse(path)
    for w in warns: print("   warn:", w)
    mesh = build(ops)
    made = []
    mesh.export(stem + ".stl"); made.append(".stl")
    if opts["obj"]: mesh.export(stem + ".obj"); made.append(".obj")
    if opts["glb"]: mesh.export(stem + ".glb"); made.append(".glb")
    if opts["png"] or opts["show"]:
        fig = render_png(mesh, stem + ".png", base)
        if opts["png"]: fig.savefig(stem + ".png", dpi=130); made.append(".png")
        if opts["show"]:
            matplotlib.use("TkAgg", force=True); plt.show()
        plt.close(fig)
    msg = ""
    if opts["blend"]:
        msg = make_blend(stem + ".stl", stem + ".blend")
        if msg.startswith("blend via"): made.append(".blend")
    size = mesh.bounds[1] - mesh.bounds[0]
    print(f"   OK  size {size[0]:.1f} x {size[1]:.1f} x {size[2]:.1f}  ->  {stem}{{{','.join(made)}}}")
    if msg and not msg.startswith("blend via"): print("   note:", msg)

# ---------------------------------------------------------------- cli
def expand(items, recursive):
    files = []
    for it in items:
        it = it.strip().strip('"').strip("'")
        if not it: continue
        if os.path.isdir(it):
            pat = os.path.join(it, "**", "*.ir") if recursive else os.path.join(it, "*.ir")
            files += sorted(glob.glob(pat, recursive=recursive))
        elif any(ch in it for ch in "*?["):
            files += sorted(glob.glob(it, recursive=recursive))
        elif os.path.isfile(it):
            files.append(it)
        else:
            print(f"!! not found: {it}")
    return files

def run(items, opts):
    files = expand(items, opts["r"])
    if not files:
        print("No .ir files found."); return 0
    bad = 0
    for i, f in enumerate(files, 1):
        print(f"[{i}/{len(files)}] {f}")
        try: process(f, opts)
        except Exception as e:
            bad += 1; print(f"   FAIL: {e}")
    print(f"Done: {len(files) - bad} ok, {bad} failed.")
    return bad

def main():
    argv = sys.argv[1:]
    if any(a in ("-h", "--help") for a in argv):
        print(__doc__); return
    opts = {"blend": "--blend" in argv, "obj": "--obj" in argv, "glb": "--glb" in argv,
            "show": "--show" in argv, "png": "--no-png" not in argv, "r": "-r" in argv, "out": None}
    items = []
    it = iter(argv)
    for a in it:
        if a == "--out": opts["out"] = next(it, None)
        elif a.startswith("-"): pass
        else: items.append(a)
    if items:
        sys.exit(1 if run(items, opts) else 0)
    print("irtool - paste a path to an .ir file or folder (blank line to quit).")
    while True:
        try: line = input("ir> ").strip()
        except (EOFError, KeyboardInterrupt): break
        if not line: break
        run([line], opts)

if __name__ == "__main__":
    main()
