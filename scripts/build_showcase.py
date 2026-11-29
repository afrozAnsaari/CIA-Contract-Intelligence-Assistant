"""Build artifacts/showcase/summary.json: the numbers the Streamlit app displays.

    python scripts/build_showcase.py

The app reads this file instead of hard-coding figures, so the page cannot drift from the
evaluation results. Sources:

* Test metrics: the committed metrics.json files of the logged test runs (nothing is re-run here).
* 95% confidence intervals: a bootstrap over the per-query rows of the final config's test run
  (artifacts/eval/final_v4_test_per_query, test run #10, a reproduction of run #9).
* Component ablation: TRAIN split only. Each row switches one component of configs/final.yaml
  off; the test split is never used for this.
* Second-stage comparison: the committed test metrics of the reranker / verifier experiments
  (test runs #6-#8, reported in REPORT.md section 14).
"""

from __future__ import annotations

import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.config import apply_overrides, load_config  # noqa: E402
from src.data import load_dataset  # noqa: E402
from src.evaluation import evaluate  # noqa: E402

EVAL = ROOT / "artifacts" / "eval"
OUT = ROOT / "artifacts" / "showcase" / "summary.json"
FINAL = "configs/final.yaml"
BOOTSTRAP_SAMPLES = 10_000

# Leave-one-out: each row turns off one component of the final configuration.
ABLATIONS = [
    ("Final configuration (all components)", {}),
    ("− contract routing (rank chunks of all 29 contracts)", {"retrieval.doc_routing.enabled": False}),
    ("− question-only ranking (rank with the full query incl. preamble)", {"query.chunk_query": "full"}),
    ("− generic-term dropping", {"query.drop_generic_terms": False}),
    ("− query expansion", {"query.expand": False}),
    ("− overlap trimming (keep overlapping passages)", {"retrieval.overlap_policy": "keep"}),
    ("− contract-name typo correction", {"query.fix_contract_typos": False}),
]

SECOND_STAGE = [
    ("BM25 only (final)", "final_v4_test"),
    ("+ MiniLM cross-encoder reranker", "cmp_test_C_cross_encoder"),
    ("+ GTE reranker", "cmp_test_D_gte_reranker"),
    ("+ LLM verifier (rescue)", "cmp_test_C_verifier_rescue"),
]


def load_metrics(run_dir: str) -> dict:
    return json.loads((EVAL / run_dir / "metrics.json").read_text(encoding="utf-8"))


def bootstrap_ci(values: list[float], seed: int = 0) -> list[float]:
    rng = random.Random(seed)
    n = len(values)
    means = sorted(sum(rng.choice(values) for _ in range(n)) / n for _ in range(BOOTSTRAP_SAMPLES))
    return [means[int(0.025 * BOOTSTRAP_SAMPLES)], means[int(0.975 * BOOTSTRAP_SAMPLES) - 1]]


def test_section() -> dict:
    final, base = load_metrics("final_v4_test"), load_metrics("baseline_test_20261102-153427")
    rows = [json.loads(line) for line in
            (EVAL / "final_v4_test_per_query" / "per_query.jsonl").read_text(encoding="utf-8").splitlines()]
    answerable = [r for r in rows if r["answerable"]]
    # The per-query file must reproduce the committed run exactly, or the intervals would describe
    # a different result.
    repro = load_metrics("final_v4_test_per_query")
    if repro["retrieval"] != final["retrieval"] or repro["abstention"] != final["abstention"]:
        raise SystemExit("per-query run does not reproduce final_v4_test; refusing to build intervals")
    ci = {f"{m}@{k}": bootstrap_ci([r["metrics"][f"{m}@{k}"] for r in answerable])
          for m in ("recall", "precision") for k in (1, 5)}
    pick = lambda m: {k: m["retrieval"][k] for k in ("precision@1", "recall@1", "precision@5", "recall@5", "recall@64")}
    return {
        "n_answerable": final["abstention"]["n_answerable"],
        "n_unanswerable": final["abstention"]["n_unanswerable"],
        "final": {**pick(final), "abstention": final["abstention"], "offset_errors": final["offset_errors"],
                  "mean_query_ms": final["operational"]["mean_query_seconds"] * 1000,
                  "peak_rss_mib": final["operational"]["peak_rss_mib"]},
        "baseline": {**pick(base), "abstention": base["abstention"], "offset_errors": base["offset_errors"]},
        "ci95": ci,
        "test_runs_logged": sum(1 for _ in open(ROOT / "artifacts" / "test_runs.jsonl", encoding="utf-8")),
    }


def ablation_section() -> list[dict]:
    base_cfg = load_config(FINAL)
    ds = load_dataset(base_cfg)
    out = []
    for label, overrides in ABLATIONS:
        cfg = apply_overrides(load_config(FINAL), overrides)
        res = evaluate(cfg, ds, "train")
        r, a = res["retrieval"], res["abstention"]
        out.append({"variant": label, "overrides": overrides, "recall@1": r["recall@1"],
                    "recall@5": r["recall@5"], "precision@5": r["precision@5"],
                    "false_abstentions": a["false_abstentions"], "correct_abstentions": a["correct_abstentions"],
                    "n_answerable": a["n_answerable"], "n_unanswerable": a["n_unanswerable"]})
        print(f"  train  {label:<70} R@1={r['recall@1']:.3f}  R@5={r['recall@5']:.3f}")
    return out


def second_stage_section() -> list[dict]:
    out = []
    for label, run in SECOND_STAGE:
        m = load_metrics(run)
        op = m["operational"]
        per_query = op["mean_verification_seconds"] or op["mean_query_seconds"]
        out.append({"variant": label, "recall@1": m["retrieval"]["recall@1"], "recall@5": m["retrieval"]["recall@5"],
                    "mean_query_ms": per_query * 1000, "peak_rss_mib": op["peak_rss_mib"]})
    return out


def main() -> None:
    summary = {"test": test_section(), "ablation_train": ablation_section(), "second_stage_test": second_stage_section()}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
