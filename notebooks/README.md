# Notebooks

Two Kaggle notebooks, run on a free T4 GPU with internet on. Their input datasets were private:
raw job-post text must never be public. Outputs are stripped before commit; ruff ignores this folder.

| Notebook | What it does |
|---|---|
| `singaldesk-ml.ipynb` | weak labelling with Qwen2.5 (3B in fp16, 7B in 4-bit) using one frozen prompt (v1) |
| `singaldesk-ml2.ipynb` | multilingual-e5-small embeddings: mean over up to 8 chunks per post, plus similarity to three ICP descriptions |

## Runs (see `docs/ml-experiments.md` for results)
| Run | Model | Input | Batch | Output |
|---|---|---|---|---|
| 1 | Qwen2.5-3B-Instruct, fp16 | gold set (400 posts) | 4 | predictions_qwen3b_v1.csv |
| 2 | Qwen2.5-7B-Instruct, 4-bit nf4 | gold set | 2 | predictions_qwen7b_v1.csv |
| 3 | Qwen2.5-7B-Instruct, 4-bit nf4 | Hacker News pool (742 posts) | 2, resumable | predictions_hn_qwen7b_v1.csv |
| 4 | multilingual-e5-small, fp16 | HN pool and gold set | 64 | embeddings_e5small_v1.npz |

## Reproduction notes
- The prompt cell is frozen. Any change after seeing results counts as tuned on the gold set.
- The notebook file holds the cells as last edited: the first and last cells of the 7B notebook are
  the Hacker News versions. The gold-set runs used the same prompt cell with the gold input file and batch sizes 4 and 2.
- 4-bit loading needs `%pip install -U "bitsandbytes>=0.46.1"` and a session restart before importing.
- The models are downloaded from Hugging Face at run time, which needs internet access.
- Data files are not in this repository; they are rebuilt with `scripts/export_kaggle_input.py` and `scripts/export_hn_pool.py`.
