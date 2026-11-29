# Contract Intelligence Assistant (CIA)

Finding the clause that answers a question in a long commercial contract is slow and easy to get
wrong. CIA retrieves **exact evidence passages** from commercial contracts for a natural-language
question:
- each passage is returned verbatim, with its document ID and exact source **character offsets**;
- when the indexed contracts don't hold enough evidence, the system **abstains** explicitly
  instead of returning weak passages.

**Dataset:** LegalBench-RAG-mini, CUAD subset (194 queries over the 29 contracts they reference).

**Results and analysis:** measured results, the experiment history, failure analysis and
protocol disclosures are in **[REPORT.md](REPORT.md)**.

**Held-out test results of the final configuration** (`configs/final.yaml`, promoted from
`candidate_v4` on 2026-11-06; test run #5, REPORT.md §14), 54 answerable / 7 unanswerable queries:

| Metric | Previous final (`overlap_up`, archived) | **Final (`candidate_v4` settings)** |
|---|---:|---:|
| precision@1 / recall@1 | 0.179 / 0.433 | **0.264 / 0.588** |
| recall@5 / F1@5 | 0.714 / 0.151 | **0.782 / 0.161** |
| false / correct abstentions | 1/54 · 7/7 | 1/54 · 7/7 |
| time per query / peak memory | < 1 ms / 55 MB | < 1 ms / 55 MB |

The test split has now been evaluated 9 times (run #9 re-ran the promoted `configs/final.yaml` and
reproduced run #5 exactly), and the promotion decision was made after seeing
run #5, so these numbers are not a fully blind estimate (REPORT.md §14.4).

CIA is a retrieval aid. It doesn't interpret contracts and doesn't give legal advice.

## Key capabilities

- **BM25 lexical retrieval:** an in-house Okapi BM25 over contract chunks
  ([`src/retrieval.py`](src/retrieval.py)).
- **Contract routing:** a query of the form `Consider the <contract>; <question>` is routed to
  one contract using its preamble, and passages are ranked inside that contract. A contract can
  also be selected explicitly.
- **Offset-preserving chunking:** chunks are exact slices of the unmodified source text, and
  every returned passage is checked against the source ([`src/chunking.py`](src/chunking.py),
  [`src/pipeline.py`](src/pipeline.py)).
- **Ranking-query processing** (used by the final config): the ranking query can drop generic
  template words ("contract", "agreement", "clause", "include") and add a controlled,
  concept-keyed clause vocabulary at reduced weight ([`src/expansion.py`](src/expansion.py)).
  Abstention signals always use the unmodified query. The ranking terms and their weights are
  recorded in every search result (`ranking_terms`) and in per-query evaluation output
  (`expansion_terms`); the CLI prints the expansion terms it used.
- **Train-calibrated abstention:** a threshold over a normalised BM25 evidence score, calibrated
  on training data only. A question that names no contract can be set to abstain with
  suggestions ([`src/abstention.py`](src/abstention.py)).
- **Deterministic, train-only improvement loop:** predeclared candidate changes, an acceptance
  rule, and a log of every decision ([`src/improvement_loop.py`](src/improvement_loop.py)).
- **CLI and Streamlit app:** both call the same `Pipeline.search`.
- **Optional dense / hybrid retrieval:** sentence-transformers embeddings and reciprocal-rank
  fusion are implemented behind an optional extra. They are **not evaluated** and **not used** by
  the baseline or final configuration.
- **Optional cross-encoder reranking (experimental, off by default):** a second stage that
  re-scores the top BM25 chunks with `cross-encoder/ms-marco-MiniLM-L-6-v2`
  ([`src/rerank.py`](src/rerank.py)). On train and on test it made retrieval **worse** than the
  final config and was rejected (REPORT.md §12, §14). A second general reranker
  (gte-reranker-modernbert-base) was also worse (§13, §14). Neither is used by any baseline,
  final or candidate config.
- **Optional evidence-support verifier (experimental, off by default):** a local LLM
  (Qwen3-1.7B via llama.cpp) checks whether the top passages contain verbatim evidence that
  answers the question; quotes are verified against the source and failures abstain
  ([`src/verify.py`](src/verify.py)). Gate/replace modes were rejected; the post-hoc rescue mode
  gave no gain on test and is not promoted (REPORT.md §13, §14).

No LLM is used at inference time. Claude Code was used as a development tool (see
[AI-tool usage](#ai-tool-usage)); it isn't part of the retrieval system.

## Setup and installation

Requirements:
- Python **≥ 3.13** (`requires-python` in [`pyproject.toml`](pyproject.toml))
- [uv](https://docs.astral.sh/uv/)
- CPU only; no GPU or API keys

Development and testing were done on Linux; other platforms haven't been tested.

```bash
git clone <repository-url> CIA && cd CIA
uv sync                      # core + dev dependencies, pinned in uv.lock
source .venv/bin/activate    # or prefix commands with `uv run`
uv sync --extra dense        # optional: dense/hybrid + reranker dependencies (CPU PyTorch, large download)
uv sync --extra verify       # optional: llama.cpp for the evidence verifier (builds from source; model 1.8 GB)
```

The alternative with pip is `pip install -r requirements.txt`. That file is exported from
`uv.lock` and holds the runtime dependencies only (no optional extras, no dev tools), which is
all the final configuration and the web app need. `requirements-all.txt` holds every extra and
dev dependency and points pip at the CPU PyTorch index.

**Environment variables:** none are required. `CIA_CONFIG` optionally selects the config used by
the Streamlit app (default `configs/final.yaml`).

## Data preparation

1. Download the public **LegalBench-RAG** dataset to any location. Only
   `benchmarks/cuad.json` and `corpus/cuad/` are used. CUAD is CC BY 4.0 and the LegalBench-RAG
   queries are MIT, as stated in the dataset's `LICENSE` file; follow those terms.
2. Copy the needed files into the repository. Only the contracts referenced by the selected
   queries are copied and indexed; files are byte-copied, checked against the dataset's
   `SHA256SUMS`, and re-running is safe.
   ```bash
   python -m src.cli prepare-data --source /path/to/legalbench-rag
   ```
3. Validate:
   ```bash
   python -m src.cli validate-data
   ```

The prepared raw data in `data/raw/legalbench-rag/` (`benchmarks/cuad.json` and the 29
referenced CUAD contracts, about 6 MB) is committed so the app can be deployed straight from git;
its licence terms are in [`data/raw/legalbench-rag/LICENSE`](data/raw/legalbench-rag/LICENSE).
`data/processed/` is gitignored. The frozen unanswerable set,
[`data/unanswerable_queries.json`](data/unanswerable_queries.json), is committed.

`validate-data` prints a JSON report and ends with `VALIDATION OK`. The expected properties are:

| Property | Expected |
|---|---|
| benchmark queries (`n_queries`) | 194 (140 train / 54 test) |
| indexed contracts | 29, equal to the referenced set |
| gold spans | 272, with 0 mismatches against the source text |
| unanswerable queries | 35 (28 train / 7 test), with no absence-term hits |
| chunk offset violations | 0 |

The `n_chunks` value comes from the config passed with `--config`. The default is
`configs/baseline.yaml`, which gives 1,617 chunks; other configs give different counts.

## Usage

Run all commands from the repository root. The examples use `configs/final.yaml` unless stated.

```bash
# A question that names its contract (CUAD style)
python -m src.cli search \
  --query "Consider the Endorsement Agreement between ABG-Shaq, LLC and Papa John's International, Inc.; What is the governing law for this contract?" \
  --top-k 5

# Select the contract explicitly (document ID or a unique substring of it)
python -m src.cli search \
  --query "What is the governing law for this contract?" \
  --document PapaJohns --top-k 5

# An unanswerable question: the system abstains
python -m src.cli search \
  --query "Who won the FIFA World Cup in 2018?" \
  --top-k 5

# JSON output
python -m src.cli search \
  --query "Who won the FIFA World Cup in 2018?" \
  --top-k 5 --json

# Use the baseline configuration
python -m src.cli search \
  --query "What is the governing law for this contract?" \
  --top-k 5 --config configs/baseline.yaml

# Print an exact source span (to check offsets)
python -m src.cli show-span --document PapaJohns --start 63649 --end 63806

# Web app (http://localhost:8501); restart it after editing a config
streamlit run app.py
CIA_CONFIG=configs/baseline.yaml streamlit run app.py

# Help
python -m src.cli --help
python -m src.cli search --help
```

**What you get back.** Each answer states whether the system *answered* or *abstained*, with the
evidence score and threshold, followed by ranked passages: rank, score, document ID,
`[start, end)` offsets and verbatim text.

**Name or select the contract.** With the final configuration, a question that doesn't name a
contract abstains with reason `contract_not_identified` and lists the three closest contracts. If
the contract is ambiguous, name it in the question or select it with `--document` (or with the
sidebar *Contract* selector in the app). A question that names no contract and matches no passage in
any contract abstains with reason `off_topic` instead, with no contract suggestions. A one-letter
typo in a contract name ("Western Cooper") is corrected when it can only mean one contract, and the
answer says so.

## Deployment (Render)

The Streamlit app runs on Render's free tier: the final configuration is BM25-only, loads in
about 1 s and uses about 55 MB of memory. The index is rebuilt in memory at startup, so no disk
or database is needed.

**Option A: Blueprint.** In the Render dashboard choose *New → Blueprint*, connect this
repository, and Render reads [`render.yaml`](render.yaml).

**Option B: manual web service.** Choose *New → Web Service*, connect the repository, and set:

| Setting | Value |
|---|---|
| Language / runtime | Python 3 |
| Branch | `main` |
| Build command | `pip install -r requirements.txt` |
| Start command | `streamlit run app.py --server.port $PORT --server.address 0.0.0.0` |
| Instance type | Free |
| Environment variable | `PYTHON_VERSION` = `3.13` |
| Environment variable (optional) | `CIA_CONFIG` = `configs/final.yaml` |
| Health check path (advanced) | `/_stcore/health` |

Notes:
- Free instances sleep after about 15 minutes without traffic; the first request after that
  takes up to a minute while the service starts again.
- The optional reranker and LLM verifier don't fit in the free tier's 512 MB and aren't
  installed by `requirements.txt`; the final configuration doesn't use them.
- Streamlit's server settings are in [`.streamlit/config.toml`](.streamlit/config.toml).
- The numbers on the page (test metrics with 95% bootstrap intervals, the train-split component
  ablation and the reranker comparison) are read from `artifacts/showcase/summary.json`. Regenerate it
  with `python scripts/build_showcase.py` after any new evaluation; it never runs the test split itself.

**Option C: Docker image.** The [`Dockerfile`](Dockerfile) builds the same app as a container
(multi-stage, Python 3.13-slim pinned by digest, non-root user, built-in health check).

```bash
docker compose up --build                 # or: docker build -t cia-app . && docker run -p 8501:8501 cia-app
# http://localhost:8501   (health: /_stcore/health)
```

On Render, choose *New → Web Service*, pick **Docker** as the language, and leave the build and
start commands empty. The image reads Render's `$PORT`, so nothing else needs setting. `CIA_CONFIG`
defaults to `configs/final.yaml` and can still be overridden.

## CLI command reference

| Subcommand | Main arguments | Purpose |
|---|---|---|
| `prepare-data` | `--source DIR` | copy `cuad.json` and the referenced contracts into `data/raw/`; write `data/processed/` |
| `validate-data` | `--config` | validate selection, split, gold spans, unanswerable set and chunk offsets |
| `build-index` | `--config` | chunk and index; write `artifacts/index/<fingerprint>/{chunks.jsonl,stats.json}` |
| `search` | `--query`, `--top-k`, `--document`, `--json`, `--config` | query the pipeline |
| `show-span` | `--document`, `--start`, `--end`, `--config` | print `document[start:end]` from the source text |
| `evaluate` | `--config`, `--split {train,test}`, `--final-test`, `--no-calibrate`, `--write-threshold`, `--out` | per-query and aggregate metrics |
| `improve` | `--config`, `--spec`, `--run-name`, `--max-iterations` | the train-only improvement loop |
| `error-analysis` | `--config`, `--out`, `--per-category` | categorised failures on the train split |
| `demo-check` | `--config`, `--top-k`, `--n-types` | PASS/FAIL battery: train queries, train negatives, unusual inputs |
| `compare` | `RUN_DIR ...`, `--k`, `--extra-k`, `--qids`, `--out` | side-by-side metrics of saved `evaluate` runs (recall@10 recomputed from stored top-10), plus a per-query rank table |

## Architecture

```
src/data.py            cuad.json -> mini() -> SHA-256 split; load referenced contracts (unmodified)
src/chunking.py        boundary-aware chunks with exact [start, end) offsets
src/text.py            search-only tokenisation; "Consider <preamble>; <question>" parsing
src/retrieval.py       BM25, contract routing, ranking, overlap handling, evidence signals
src/rerank.py          optional second stage: cross-encoder reranking of BM25 candidates (off by default)
src/abstention.py      abstention rule and train-only threshold calibration
src/pipeline.py        Pipeline.search: shared by the CLI, the app and evaluation
src/metrics.py         character-level precision/recall/F1@k; abstention metrics
src/evaluation.py      per-query and aggregate results; test-run log
src/diagnostics.py     failure categories and error-analysis output
src/improvement_loop.py  train-only candidate evaluation and acceptance
src/demo_check.py      demo battery
src/compare.py         read-only comparison of saved evaluation runs
src/cli.py, app.py     CLI and Streamlit front ends
```

Flow for one query in the final configuration:

```
query ─► parse "Consider <preamble>; <question>"
        ─► route: preamble ─► one contract     (or --document; no contract named ─► abstain + suggestions)
        ─► rank: question ─► BM25 over that contract's chunks
        ─► overlap handling: overlapping same-contract passages trimmed to their uncovered part
        ─► abstain? full-query evidence score < calibrated threshold
        ─► output: ranked passages with exact source offsets, or an abstention
```

## Configuration

| File | Role |
|---|---|
| [`configs/baseline.yaml`](configs/baseline.yaml) | initial BM25 configuration: full-query ranking over all contracts; threshold stored after train calibration |
| [`configs/final.yaml`](configs/final.yaml) | **final configuration** (`final_v4`): `candidate_v4` promoted on 2026-11-06, i.e. the run-3 configuration + generic-term removal + query expansion; test run #5 (REPORT.md §14). Used by default by the CLI and the app |
| [`configs/candidate_v4.yaml`](configs/candidate_v4.yaml) | identical settings to `final.yaml` (same fingerprint `8f6d2afd50a4819e`), accepted by the train-only loop run 4 (REPORT.md §11); kept because experiment configs and older commands reference it |
| [`configs/archive/final_overlap_up.yaml`](configs/archive/final_overlap_up.yaml) | previous final (`overlap_up`), selected by loop run 3 from `artifacts/loop/run3/accepted_config.yaml` plus `query.require_contract: true`; test runs #2 and #4. Kept unchanged for reproducibility |
| [`configs/loop.yaml`](configs/loop.yaml) | loop protocol (primary metric, guardrails, tolerances) and candidate list (runs 1–3), with a change log |
| [`configs/loop_v4.yaml`](configs/loop_v4.yaml) | same protocol; candidates for run 4, starting from the then-final `overlap_up` (now `configs/archive/final_overlap_up.yaml`) |
| [`configs/experiments/`](configs/experiments/) | single-change ablation configs (B, C, D, exp 4, exp 5) used in REPORT.md §11.7–11.9; `exp6_cross_encoder.yaml` (`candidate_v4` + reranking of the top 50) and `exp6b_cross_encoder_k10.yaml` (top 10) used in §12; `exp7_gte_reranker.yaml` and `exp8*_verifier_*.yaml` (gate, replace, post-hoc rescue) used in §13 |

**Reranker options** (`reranker:` section; `enabled: false` unless set): `backend` (`cross_encoder`),
`model_name`, `candidate_k` (BM25 chunks re-scored; the result count is still `--top-k`),
`batch_size`, `device` (`cpu`), `max_length`, `query_text` (`question` | `full`) and
`local_files_only` (`true` = offline after the first download). Reranking changes only the
order: offsets, text and the BM25 `score` are preserved, and each reranked passage also carries
`rerank_score` and `bm25_rank`. Abstention still uses the configured BM25 signal. It needs
`uv sync --extra dense` and a one-time download of the model (about 87 MB, Apache-2.0).

**Verifier options** (`verifier:` section; `enabled: false` unless set): `model_repo` /
`model_file` (GGUF on the Hugging Face Hub), `mode` (`gate` | `replace` | `rescue`), `top_k`
(passages shown), `min_quote_chars`, `answer_on_ambiguous` (default false = fail closed),
`n_ctx`, `n_threads`, `max_new_tokens`, `timeout_seconds`, `seed`, `local_files_only`, `cache`
(raw outputs under `artifacts/cache/verifier/`). It costs about 26 s per verified query and
2.5 GB RAM on a 6-core CPU.

All keys and their defaults are in [`src/config.py`](src/config.py) (`DEFAULTS`). Read the YAML
files for current values.

## Reproduction runbook

### A. Fresh reproduction (train only; recommended order)

This is the recommended workflow for a fresh run. It isn't a record of the order in which the
original experiments happened; see REPORT.md §10 for that.

```bash
uv sync && source .venv/bin/activate
python -m src.cli prepare-data --source /path/to/legalbench-rag
python -m src.cli validate-data                                   # expect VALIDATION OK
python -m pytest -q
python -m src.cli evaluate --config configs/baseline.yaml         # baseline, train split
python -m src.cli improve --config configs/baseline.yaml --spec configs/loop.yaml --run-name <new-name>
#   -> artifacts/loop/<new-name>/{loop.log,iterations.jsonl,accepted_config.yaml,summary.json}
#   promote: copy accepted_config.yaml to a config file; set status: final; add
#   query.require_contract: true to match configs/archive/final_overlap_up.yaml
python -m src.cli evaluate --config configs/archive/final_overlap_up.yaml --no-calibrate   # previous final, train
python -m src.cli improve --config configs/archive/final_overlap_up.yaml --spec configs/loop_v4.yaml --run-name <new-name>
#   run 4 (spec v4) starts from overlap_up; its accepted config is configs/candidate_v4.yaml,
#   which was promoted to configs/final.yaml (REPORT.md §14)
python -m src.cli evaluate --config configs/final.yaml --no-calibrate          # final, train split
# ablation (train; threshold calibrated per config; use new --out names):
python -m src.cli evaluate --config configs/experiments/exp1_drop_generic.yaml --out artifacts/eval/<new>_B
python -m src.cli evaluate --config configs/experiments/exp2_expansion.yaml --out artifacts/eval/<new>_C
python -m src.cli evaluate --config configs/experiments/exp3_drop_generic_expansion.yaml --out artifacts/eval/<new>_D
# cross-encoder reranking experiment (train; needs `uv sync --extra dense`; REPORT.md §12):
python -m src.cli evaluate --config configs/archive/final_overlap_up.yaml --out artifacts/eval/<new>_A
python -m src.cli evaluate --config configs/candidate_v4.yaml --out artifacts/eval/<new>_B
python -m src.cli evaluate --config configs/experiments/exp6_cross_encoder.yaml --out artifacts/eval/<new>_C
python -m src.cli compare artifacts/eval/<new>_A artifacts/eval/<new>_B artifacts/eval/<new>_C \
  --qids cuad-51b4e44436 cuad-0f789ebcf3 cuad-05251665f3 cuad-3fdb534e55 cuad-5fce387d80 cuad-7646cba011
python -m src.cli demo-check --config configs/experiments/exp6_cross_encoder.yaml
python -m src.cli error-analysis --config configs/final.yaml            # train split
python -m src.cli demo-check --config configs/final.yaml
streamlit run app.py
```

Notes:
- In a fresh run, freeze and commit `data/unanswerable_queries.json` before starting the loop.
- Use a new `--run-name`; reusing one overwrites that directory.
- Train evaluations re-calibrate the abstention threshold unless you pass `--no-calibrate`.

### B. Inspect the existing evaluation artifacts (no new test run)

The reported baseline and final test metrics are already saved. Inspect them without rerunning:

```bash
cat artifacts/test_runs.jsonl                                       # every recorded test evaluation (9)
cat artifacts/eval/cmp_test_B_candidate_v4/metrics_by_k.csv         # final (candidate_v4 settings), test run #5
cat artifacts/eval/overlap_up_test_20261102-153405/metrics_by_k.csv # previous final, test run #2
cat artifacts/eval/baseline_test_20261102-153427/metrics_by_k.csv   # baseline, test run #3
python -m src.cli compare artifacts/eval/overlap_up_test_20261102-153405 \
  artifacts/eval/cmp_test_B_candidate_v4 artifacts/eval/cmp_test_C_cross_encoder \
  artifacts/eval/cmp_test_D_gte_reranker artifacts/eval/cmp_test_C_verifier_rescue   # REPORT.md §14
cat artifacts/loop/run4_v4/summary.json                             # loop run that accepted candidate_v4
```

### C. New test evaluation (only for a newly frozen configuration)

> **Warning:** this runs the held-out test split and appends a record to
> `artifacts/test_runs.jsonl`. Test results must not be used to tune or select configurations.
> You don't need it to inspect the existing results (section B).

```bash
python -m src.cli evaluate --config configs/final.yaml --split test --final-test
```

The CLI refuses to evaluate the test split without `--final-test`, and it never re-calibrates
the threshold on test.

## Testing

```bash
python -m pytest -q          # most recent run: 167 passed, 1 xfailed
```

| File | Covers |
|---|---|
| `tests/test_metrics.py` | exact/partial coverage, extra text, wrong document, multiple gold spans, overlapping passages, empty retrieval, k cutoffs, aggregation, abstention-metric denominators |
| `tests/test_data.py` | `mini()` determinism, split, gold-span validation, negative-set contract, idempotent data preparation |
| `tests/test_chunking.py` | offset invariants, overlap behaviour, boundary preference |
| `tests/test_retrieval.py` | BM25 against a hand-computed score, ranking/ties, top-k, routing, overlap policies, contract identity, document filter (must return evidence: alias, full ID, invalid, no relevant passages, override of a named contract), generic-term removal, query expansion, passage refinement, abstention signals, dense/hybrid paths with a stub encoder |
| `tests/test_abstention.py` | threshold equality, calibration, single- and two-threshold rules, false abstention and failure to abstain |
| `tests/test_improvement_loop.py` | one-command run, train-only data, logging, rejected candidates never overwrite the accepted config, frozen-set integrity, reproducibility |
| `tests/test_rerank.py` | reranker on/off, ordering, ties, empty and short candidate lists, duplicates, preserved ids/offsets/text/BM25 scores, stored reranker scores, lazy CPU loading, batch size, load/inference failures, document filter, unchanged abstention, evaluation and `compare` output (mocked models); one optional real-model smoke test (`dense` marker, skipped if the model isn't cached) |
| `tests/test_verify.py` | verifier: supported / insufficient / ambiguous, conflicting passages, invalid JSON, fabricated passage ids and quotes, missing evidence, prompt injection inside passages, timeouts and load failures (fail closed), cache, gate/replace/rescue combination, unchanged ranking, evaluation output (mocked generators) |
| `tests/test_end_to_end.py` | CLI, headless Streamlit (`AppTest`), invalid config, evaluation outputs, test-split refusal, `show-span`, `demo-check` |

The one `xfailed` test is intentional: `test_real_bicycletx_ip_is_answered` is marked
`xfail(strict=True)` to record a known false abstention (REPORT.md §11.8). It reports `x` while
the limitation exists, and turns into a failure (XPASS) if a change ever fixes it, so the marker
must then be removed deliberately.

Most tests use small synthetic fixtures (`tests/conftest.py`). Tests marked `real_data` need the
prepared benchmark under `data/raw/` and are skipped otherwise.

`demo-check` is a separate manual battery; its results are diagnostic, not acceptance criteria.

| Config | A answerable | B unanswerable | C input handling |
|---|---|---|---|
| `configs/archive/final_overlap_up.yaml` (previous final) | 4/10 | 4/4 | 14/14 |
| `configs/final.yaml` (= `candidate_v4`) | **8/10** | 4/4 | 14/14 |
| `configs/experiments/exp6_cross_encoder.yaml` (rejected) | 6/10 | 4/4 | 14/14 |
| `configs/experiments/exp8c_verifier_rescue.yaml` (post-hoc, not promoted) | 9/10 | 4/4 | 14/14 |

With the final config, the two remaining group-A failures are genuine errors: one ranking miss
(Theravance; the gold passage is at rank 6) and one false abstention (BicycleTX IP). Failures in
group A are genuine retrieval errors. Group C has 14 checks since its
document-filter check was corrected (REPORT.md §11).

## Assumptions and limitations

- **Query format.** Contract routing expects a CUAD-style "Consider …;" preamble. Free-form
  references to a contract aren't resolved.
- **Single-contract routing.** Each query is routed to one contract. A wrong routing decision
  means no correct evidence can be returned.
- **Low precision.** Returned passages are much longer than typical gold spans, so most of the
  returned text isn't the answer.
- **Lexical matching.** Paraphrased clauses with different vocabulary can be missed. The query
  expansion in the final config covers a fixed set of clause concepts only. On test, 9/54
  answerable questions (mostly "is there a … clause" questions) have no gold text in the top 5.
- **Dense/hybrid retrieval** is implemented but not evaluated.
- **Cross-encoder reranking** (two general-domain models) was evaluated on train and test and
  lowered retrieval quality; it stays off (REPORT.md §12–§14).
- **The evidence verifier** is slow on CPU (about 26 s per verified query) and, as a sole
  decision-maker, far too strict (88/140 false abstentions); see REPORT.md §13.
- **The unanswerable set** is hand-authored (35 queries), and only 7 fall in the test split, so
  evidence about abstention is limited.
- **Test-split reuse.** The test split has been evaluated 9 times, and the final config was
  promoted after seeing its test result (REPORT.md §14.4).
- **Small benchmark.** 29 contracts, shared between train and test.
- **Offsets** are Python string indices into the file as read by
  `open(path, encoding="utf-8").read()` (default text mode, universal newlines).
- **Retrieval isn't legal relevance.** A returned passage isn't a legal conclusion, an abstention
  doesn't prove a clause is absent, and scores aren't probabilities. This isn't legal advice.

## AI-tool usage

- **Tool:** this project was developed with **Claude Code** (Anthropic) as an AI coding
  assistant.
- **AI-assisted:** most of the source code, tests, configurations, the unanswerable-query set and
  drafts of the documentation were generated with the assistant, at the developer's direction.
- **Run by the developer locally:** dependency installation, data preparation, test runs, train
  and test evaluations, and all improvement-loop runs. The outputs were reviewed with the
  assistant.
- **Corrections during development:** some AI-suggested example queries were wrong; the
  developer caught them, and they were replaced with verified ones. Design changes (question-only
  ranking with full-query abstention, contract-identity abstention) came from reviewing
  train-split diagnostics.
- **Responsibility:** the developer reviewed the implementation and is responsible for it.
- **No runtime LLM:** an LLM is not part of the retrieval system.

## Report

The evaluation setup, baseline-versus-final results, iteration history, error analysis,
limitations and the test-evaluation history are in **[REPORT.md](REPORT.md)**.
