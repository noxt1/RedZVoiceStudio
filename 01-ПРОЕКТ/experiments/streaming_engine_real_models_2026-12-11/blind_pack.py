"""Build a blind listening pack (old vs new engine) from validation audio.

Each pair is two WAV files with hidden labels (A/B randomised). The key is
written separately; the owner listens in his own player. Human listening is
UNVERIFIED until he actually listens.

Run (any Python with no extra deps; the engine venv is fine):
    python experiments/streaming_engine_real_models_2026-12-11/blind_pack.py
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import real_models as rm  # noqa: E402


def _sha256(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()[:16]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--validation", default=os.path.join(
        rm.OUT_ROOT, "results", "validation.json"))
    parser.add_argument("--out", default=os.path.join(
        rm.OUT_ROOT, "blind_pack"))
    parser.add_argument("--seed", type=int, default=20261211)
    args = parser.parse_args()

    with open(args.validation, encoding="utf-8") as handle:
        data = json.load(handle)
    old, new = data.get("old"), data.get("new")
    if not old or not new:
        print("validation.json needs both old and new sections")
        return 1

    rng = random.Random(args.seed)
    os.makedirs(args.out, exist_ok=True)
    old_out = {row["id"]: row for row in old["outgoing"]}
    old_in = {row["id"]: row for row in old["incoming"]}
    new_out = {pair["ru_id"]: pair["outgoing"] for pair in new["pairs"]}
    new_in = {pair["es_id"]: pair["incoming"] for pair in new["pairs"]}

    pairs = []
    for item_id, old_row, new_row, direction in (
            [(i, old_out[i], new_out.get(i), "ru-es") for i in old_out]
            + [(i, old_in[i], new_in.get(i), "es-ru") for i in old_in]):
        old_path = old_row.get("audio_path") or ""
        new_path = (new_row or {}).get("audio_path") or ""
        if not (os.path.isfile(old_path) and os.path.isfile(new_path)):
            continue
        flip = rng.random() < 0.5
        labels = {"A": "new" if flip else "old",
                  "B": "old" if flip else "new"}
        paths = {"new": new_path, "old": old_path}
        index = len(pairs) + 1
        entry = {"pair": index, "item": item_id, "direction": direction,
                 "A": labels["A"], "B": labels["B"],
                 "old_text": old_row.get("mt_text", ""),
                 "new_text": (new_row or {}).get("mt_text", ""),
                 "files": {}, "sha256": {}, "identical": _sha256(
                     old_path) == _sha256(new_path)}
        for label in ("A", "B"):
            source = paths[labels[label]]
            target = os.path.join(args.out, f"pair_{index:02d}_{label}.wav")
            shutil.copyfile(source, target)
            entry["files"][label] = os.path.basename(target)
            entry["sha256"][label] = _sha256(target)
        pairs.append(entry)

    key = {"date": "2026-12-11", "seed": args.seed,
           "source_validation": args.validation,
           "instructions": "listen to pair_XX_A.wav and pair_XX_B.wav; "
                           "preference is recorded by the owner, labels are "
                           "in this key only",
           "human_listening": "UNVERIFIED - owner has not listened yet",
           "pairs": pairs}
    key_path = os.path.join(args.out, "key.json")
    with open(key_path, "w", encoding="utf-8") as handle:
        json.dump(key, handle, ensure_ascii=False, indent=2)
    identical = sum(1 for pair in pairs if pair["identical"])
    print(f"pairs: {len(pairs)} (identical audio: {identical})")
    print(f"pack: {args.out}")
    print(f"key:  {key_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
