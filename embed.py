"""
embed.py - sentence embeddings for every text_ok review (main sample + Big Walk case study).

    python embed.py                              # all-MiniLM-L6-v2 (384-d), GPU if available
    python embed.py --model all-mpnet-base-v2    # larger model (768-d), slower, a bit better

Writes data/processed/embeddings/<model>/:
    ids.parquet   recommendationid for each row of the matrix (sorted by recommendationid)
    emb.npy       float32 [n_reviews, dim], L2-normalized, so a dot product = cosine similarity

Works in chunks of 50,000 reviews and saves each one, so Ctrl+C or a crash only loses
the chunk in progress. Rerun the same command to continue. Once emb.npy exists, rerunning
embeds only reviews added to reviews.parquet since then (e.g. new case-study reviews)
and appends them; earlier rows never move.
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
    r = r[r["text_ok"]].set_index("recommendationid")["text"]
    out = Path(args.data) / "embeddings" / args.model.split("/")[-1]
    (out / "chunks").mkdir(parents=True, exist_ok=True)

    # Row order is fixed by ids.parquet once it exists; reviews added later are appended.
    ids_path = out / "ids.parquet"
    if ids_path.exists():
        order = pd.read_parquet(ids_path)["recommendationid"]
        gone = ~order.isin(r.index)
        if gone.any():
            sys.exit(f"{gone.sum():,} embedded reviews are no longer text_ok in reviews.parquet - "
                     f"delete {out} and rerun")
    else:
        order = pd.Series(np.sort(r.index.to_numpy()), name="recommendationid")
        order.to_frame().to_parquet(ids_path, index=False)
    new_ids = np.sort(r.index.difference(pd.Index(order)).to_numpy())          # hash-based, fast

    device = "cuda" if torch.cuda.is_available() else "cpu"
    print(f"device: {device} {torch.cuda.get_device_name(0) if device == 'cuda' else '(no GPU found)'}")
    model = SentenceTransformer(args.model, device=device)

    e = model.encode(["runs like garbage", "terrible optimization", "great story"], normalize_embeddings=True)
    print(f"sanity check - similarity: 'runs like garbage' vs 'terrible optimization' {e[0] @ e[1]:.2f}, "
          f"vs 'great story' {e[0] @ e[2]:.2f}  (first should be clearly higher)")

    emb_path = out / "emb.npy"
    if not emb_path.exists():
        texts_all = r.loc[order].tolist()
        n = len(texts_all)
        starts = list(range(0, n, CHUNK))
        print(f"{n:,} reviews in {len(starts)} chunks")
        for i, start in enumerate(starts):
            f = out / "chunks" / f"{i:03d}.npy"
            if f.exists():
                continue
            t0 = time.time()
            texts = texts_all[start:start + CHUNK]
            emb = model.encode(texts, batch_size=args.batch, normalize_embeddings=True,
                               convert_to_numpy=True, show_progress_bar=True)
            np.save(f, emb.astype(np.float32))
            print(f"chunk {i + 1}/{len(starts)} saved ({len(texts) / (time.time() - t0):,.0f} reviews/s)")
        emb = np.concatenate([np.load(out / "chunks" / f"{i:03d}.npy") for i in range(len(starts))])
        assert len(emb) == n
        np.save(emb_path, emb)
        print(f"wrote {emb_path}: {emb.shape[0]:,} x {emb.shape[1]}")

    if len(new_ids):
        print(f"embedding {len(new_ids):,} reviews added since the last run...")
        emb_new = model.encode(r.loc[new_ids].tolist(), batch_size=args.batch, normalize_embeddings=True,
                               convert_to_numpy=True, show_progress_bar=True).astype(np.float32)
        emb = np.concatenate([np.load(emb_path), emb_new])
        np.save(emb_path, emb)
        pd.concat([order, pd.Series(new_ids, name="recommendationid")]).to_frame() \
            .to_parquet(ids_path, index=False)
        print(f"appended: {emb_path} is now {emb.shape[0]:,} x {emb.shape[1]}")
    else:
        print("no new reviews to embed")
    print(f"done. ({emb_path.stat().st_size / 1e9:.2f} GB; the chunks folder can be deleted)")


if __name__ == "__main__":
    main()