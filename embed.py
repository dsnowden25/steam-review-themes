"""
embed.py - sentence embeddings for every text_ok review (main sample + Big Walk case study).

    python embed.py                              # all-MiniLM-L6-v2 (384-d), GPU if available
    python embed.py --model all-mpnet-base-v2    # larger model (768-d), slower, a bit better

Writes data/processed/embeddings/<model>/:
    ids.parquet   recommendationid for each row of the matrix (sorted by recommendationid)
    emb.npy       float32 [n_reviews, dim], L2-normalized, so a dot product = cosine similarity

Works in chunks of 50,000 reviews and saves each one, so Ctrl+C or a crash only loses
the chunk in progress. Rerun the same command to continue.
"""
import argparse
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import torch
from sentence_transformers import SentenceTransformer

CHUNK = 50_000


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", default="all-MiniLM-L6-v2")
    ap.add_argument("--batch", type=int, default=256)
    ap.add_argument("--data", default="data/processed")
    args = ap.parse_args()

    r = pd.read_parquet(Path(args.data) / "reviews.parquet", columns=["recommendationid", "text", "text_ok"])
    r = r[r["text_ok"]].sort_values("recommendationid").reset_index(drop=True)
    out = Path(args.data) / "embeddings" / args.model.split("/")[-1]
    (out / "chunks").mkdir(parents=True, exist_ok=True)

    ids_path = out / "ids.parquet"
    if ids_path.exists():
        old = pd.read_parquet(ids_path)["recommendationid"]
        if not old.equals(r["recommendationid"]):
            sys.exit(f"reviews.parquet changed since the last run - delete {out} and rerun")
    else:
        r[["recommendationid"]].to_parquet(ids_path, index=False)

    device = "cuda" if torch.cuda.is_available() else "cpu"
    print(f"device: {device} {torch.cuda.get_device_name(0) if device == 'cuda' else '(no GPU found)'}")
    model = SentenceTransformer(args.model, device=device)

    e = model.encode(["runs like garbage", "terrible optimization", "great story"], normalize_embeddings=True)
    print(f"sanity check - similarity: 'runs like garbage' vs 'terrible optimization' {e[0] @ e[1]:.2f}, "
          f"vs 'great story' {e[0] @ e[2]:.2f}  (first should be clearly higher)")

    n = len(r)
    starts = list(range(0, n, CHUNK))
    print(f"{n:,} reviews in {len(starts)} chunks")
    for i, start in enumerate(starts):
        f = out / "chunks" / f"{i:03d}.npy"
        if f.exists():
            continue
        t0 = time.time()
        texts = r["text"].iloc[start:start + CHUNK].tolist()
        emb = model.encode(texts, batch_size=args.batch, normalize_embeddings=True,
                           convert_to_numpy=True, show_progress_bar=True)
        np.save(f, emb.astype(np.float32))
        print(f"chunk {i + 1}/{len(starts)} saved ({len(texts) / (time.time() - t0):,.0f} reviews/s)")

    emb = np.concatenate([np.load(out / "chunks" / f"{i:03d}.npy") for i in range(len(starts))])
    assert len(emb) == n
    np.save(out / "emb.npy", emb)
    print(f"wrote {out / 'emb.npy'}: {emb.shape[0]:,} x {emb.shape[1]} "
          f"({emb.nbytes / 1e9:.2f} GB). The chunks folder can be deleted.")


if __name__ == "__main__":
    main()
