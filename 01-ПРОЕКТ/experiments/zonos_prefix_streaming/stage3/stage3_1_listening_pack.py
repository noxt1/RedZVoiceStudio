"""Stage 3.1 blind listening pack (research only).

Rebuilds the owner's listening package from the EXISTING Stage 3 quality pack:
WAVs are copied byte-for-byte (no normalization, compression or EQ), every file
gets a neutral random id, the pair order and the X/Y position inside each pair
are shuffled with a fixed seed, and the mode mapping goes to a key file that is
kept OUTSIDE the listening package.

Usage (any Python with stdlib):
  python stage3/stage3_1_listening_pack.py \
      --src B:\\...\\quality-20261210T050728Z-eca6d908\\quality_pack \
      --out B:\\...\\stage3-1-t7\\listening_pack \
      --key B:\\...\\stage3-1-t7\\listening_key.csv \
      --pairs B:\\...\\stage3-1-t7\\listening_pairs.csv \
      --manifest B:\\...\\stage3-1-t7\\listening_pack_sha256.txt
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import os
import random
import shutil


def sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--key", required=True)
    ap.add_argument("--pairs", required=True)
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--seed", type=int, default=20261210)
    args = ap.parse_args()

    rng = random.Random(args.seed)
    with open(os.path.join(args.src, "key.csv"), encoding="utf-8") as fh:
        src = list(csv.DictReader(fh))

    os.makedirs(args.out, exist_ok=True)
    pairs = []
    for row in src:
        ids = {"baseline": f"{rng.getrandbits(32):08x}",
               "prefix": f"{rng.getrandbits(32):08x}"}
        slots = ["X", "Y"]
        rng.shuffle(slots)
        pos = {slots[0]: "baseline", slots[1]: "prefix"}
        for slot in ("X", "Y"):
            mode = pos[slot]
            src_name = row["file_full_synthesis"] if mode == "baseline" \
                else row["file_prefix_stream"]
            shutil.copyfile(os.path.join(args.src, src_name),
                            os.path.join(args.out, f"{ids[mode]}.wav"))
        pairs.append({"pair": len(pairs) + 1, "phrase_id": row["phrase_id"],
                      "lang": row["lang"], "bucket": row["bucket"],
                      "category": row["category"], "text": row["text"],
                      "id_X": ids["baseline"] if pos["X"] == "baseline" else ids["prefix"],
                      "id_Y": ids["prefix"] if pos["Y"] == "prefix" else ids["baseline"],
                      "mode_X": pos["X"], "mode_Y": pos["Y"]})
    rng.shuffle(pairs)
    for i, p in enumerate(pairs, 1):
        p["pair"] = i

    # key: mode mapping, kept outside the listening package
    with open(args.key, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["pair", "file_id", "slot", "mode", "phrase_id", "text"])
        for p in pairs:
            w.writerow([p["pair"], p["id_X"], "X", p["mode_X"], p["phrase_id"], p["text"]])
            w.writerow([p["pair"], p["id_Y"], "Y", p["mode_Y"], p["phrase_id"], p["text"]])

    # pair list: grouping only, no mode - may live inside the package
    with open(args.pairs, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["pair", "file_X", "file_Y"])
        for p in pairs:
            w.writerow([p["pair"], p["id_X"], p["id_Y"]])
    shutil.copyfile(args.pairs, os.path.join(args.out, "pairs.csv"))

    with open(os.path.join(args.out, "LISTEN_README.txt"), "w", encoding="utf-8") as fh:
        fh.write(
            "Blind listening package - Auraloom Stage 3.1\n"
            "===========================================\n"
            "12 pairs of WAV files, one pair per text. pairs.csv lists the two\n"
            "files of every pair (X and Y). The order inside a pair and the pair\n"
            "order are random.\n\n"
            "Use normal headphones at a comfortable fixed volume. Do not change\n"
            "volume between pairs. Play each file fully, at most 3 times. Rate\n"
            "each file independently, then say which one you prefer.\n\n"
            "Fill STAGE3_1_HUMAN_LISTENING_RESULTS.md (one block per pair).\n"
            "Do not try to guess which file is which - there is no metadata in\n"
            "this package by design.\n")

    # manifest of everything in the package
    lines = []
    for name in sorted(os.listdir(args.out)):
        path = os.path.join(args.out, name)
        if os.path.isfile(path):
            lines.append(f"{sha256(path)}  {name}")
    with open(args.manifest, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    print(f"pack: {len(pairs)} pairs, {len(pairs) * 2} WAVs -> {args.out}")
    print(f"key (outside the pack): {args.key}")
    print(f"manifest: {args.manifest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
