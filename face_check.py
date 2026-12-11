import os
os.environ["TF_CPP_MIN_LOG_LEVEL"] = "3"

from deepface import DeepFace

MODELS = ["ArcFace", "Facenet512", "VGG-Face"]


def ask_path(label):
    while True:
        p = input(f"{label}: ").strip().strip('"').strip("'")
        p = os.path.expanduser(p)
        if os.path.isfile(p):
            return p
        print("  File not found, try again (drag the file into the terminal to paste its path).")


def compare(img1, img2):
    votes = []
    for m in MODELS:
        try:
            try:
                r = DeepFace.verify(img1, img2, model_name=m,
                                    detector_backend="retinaface",
                                    enforce_detection=True)
                note = ""
            except ValueError:
                r = DeepFace.verify(img1, img2, model_name=m,
                                    detector_backend="retinaface",
                                    enforce_detection=False)
                note = "  (face not clearly detected, less reliable)"
            votes.append(r["verified"])
            tag = "MATCH" if r["verified"] else "NO MATCH"
            print(f"  {m:<11} {tag:<9} distance={r['distance']:.3f} threshold={r['threshold']:.3f}{note}")
        except Exception as e:
            print(f"  {m:<11} error: {e}")

    print()
    if not votes:
        print("No model could run. Check the error messages above.")
    elif all(votes):
        print("Result: all models say SAME person (still not proof).")
    elif not any(votes):
        print("Result: all models say DIFFERENT people (still not proof).")
    else:
        print(f"Result: models disagree ({sum(votes)}/{len(votes)} say match) -> inconclusive.")


def main():
    print("=== Face Compare (runs locally) ===")
    while True:
        a = ask_path("Path to image 1")
        b = ask_path("Path to image 2")
        print("\nComparing, first run downloads models, so it may take a while...\n")
        compare(a, b)
        again = input("\nCompare another pair? (y/n): ").strip().lower()
        if again != "y":
            break


if __name__ == "__main__":
    main()
