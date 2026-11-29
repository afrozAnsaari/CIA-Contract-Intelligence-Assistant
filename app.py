"""Streamlit web UI for Contract Intelligence Assistant (CIA).

Run from the repository root:  streamlit run app.py
Config path can be overridden with the CIA_CONFIG environment variable.
"""

from __future__ import annotations

import html
import json
import os
import time
from pathlib import Path

import streamlit as st

from src.pipeline import DISCLAIMER, Pipeline, PipelineError

CONFIG = os.environ.get("CIA_CONFIG", "configs/final.yaml")
# Evaluation numbers shown on the page; regenerate with `python scripts/build_showcase.py`.
SUMMARY_PATH = Path(__file__).resolve().parent / "artifacts" / "showcase" / "summary.json"

# Human-readable titles mapping raw SEC EDGAR / CUAD filenames to clean display names
CONTRACT_PRETTY_NAMES: dict[str, str] = {
    "ALCOSTORESINC_12_14_2005-EX-10.26-AGENCY AGREEMENT": "Alco Stores — Agency Agreement (2005)",
    "ArcGroupInc_20171211_8-K_EX-10.1_10976103_EX-10.1_Sponsorship Agreement": "Arc Group — Sponsorship Agreement (2017)",
    "BICYCLETHERAPEUTICSPLC_03_10_2020-EX-10.11-SERVICE AGREEMENT": "Bicycle Therapeutics — Service Agreement (2020)",
    "BONTONSTORESINC_04_20_2018-EX-99.3-AGENCY AGREEMENT": "Bon-Ton Stores — Agency Agreement (2018)",
    "CANOPETROLEUM,INC_12_13_2007-EX-10.1-Sponsorship Agreement": "Cano Petroleum — Sponsorship Agreement (2007)",
    "DUOSTECHNOLOGIESGROUP,INC_04_21_2009-EX-10.1-STRATEGIC ALLIANCE AGREEMENT": "Duos Technologies — Strategic Alliance (2009)",
    "DYNAMEXINC_06_06_1996-EX-10.4-TRANSPORTATION SERVICES AGREEMENT": "Dynamex Inc. — Transportation Services (1996)",
    "DeltathreeInc_19991102_S-1A_EX-10.19_6227850_EX-10.19_Co-Branding Agreement_ Service Agreement": "Deltathree — Co-Branding & Service Agreement (1999)",
    "FLOTEKINDUSTRIESINCCN_05_09_2019-EX-10.1-SUPPLY AGREEMENT": "Flotek Industries — Supply Agreement (2019)",
    "GluMobileInc_20070319_S-1A_EX-10.09_436630_EX-10.09_Content License Agreement4": "Glu Mobile — Content License Agreement (2007)",
    "HOLIDAYRVSUPERSTORESINC_04_15_2002-EX-10.13-ENDORSEMENT AGREEMENT": "Holiday RV Superstores — Endorsement Agreement (2002)",
    "HPILHOLDING_01_07_2015-EX-99.1-COOPERATION AGREEMENT": "HPIL Holding — Cooperation Agreement (2015)",
    "HealthcareIntegratedTechnologiesInc_20190812_8-K_EX-10.1_11776966_EX-10.1_Reseller Agreement": "Healthcare Integrated Tech — Reseller Agreement (2019)",
    "IGENEBIOTECHNOLOGYINC_05_13_2003-EX-1-JOINT VENTURE AGREEMENT": "Igene Biotechnology — Joint Venture Agreement (2003)",
    "KINGPHARMACEUTICALSINC_08_09_2006-EX-10.1-PROMOTION AGREEMENT": "King Pharmaceuticals & Depomed — Promotion Agreement (2006)",
    "Loop Industries, Inc. - Marketing Agreement": "Loop Industries — Marketing Agreement",
    "MJBIOTECH,INC_12_06_2018-EX-99.01-JOINT VENTURE AGREEMENT": "MJ Biotech — Joint Venture Agreement (2018)",
    "ON2TECHNOLOGIES,INC_11_17_2006-EX-10.3-SUPPORT AND MAINTENANCE AGREEMENT": "On2 Technologies — Support & Maintenance (2006)",
    "PREMIERBIOMEDICALINC_05_14_2020-EX-10.2-INTELLECTUAL PROPERTY AGREEMENT": "Premier Biomedical — IP Agreement (2020)",
    "PapaJohnsInternationalInc_20190617_8-K_EX-10.1_11707365_EX-10.1_Endorsement Agreement": "Papa John's & ABG-Shaq — Endorsement Agreement (2019)",
    "PcquoteComInc_19990721_S-1A_EX-10.11_6377149_EX-10.11_Co-Branding Agreement1": "PC Quote — Co-Branding Agreement (1999)",
    "PenntexMidstreamPartnersLp_20150416_S-1A_EX-10.4_9042833_EX-10.4_Transportation Agreement": "PennTex Midstream — Gas Transportation Agreement (2015)",
    "RgcResourcesInc_20151216_8-K_EX-10.3_9372751_EX-10.3_Franchise Agreement": "RGC Resources — Franchise Agreement (2015)",
    "SUCAMPOPHARMACEUTICALS,INC_11_04_2015-EX-10.2-STRATEGIC ALLIANCE AGREEMENT": "Sucampo Pharmaceuticals — Strategic Alliance (2015)",
    "THERAVANCEBIOPHARMA,INC_05_08_2020-EX-10.2-SERVICE AGREEMENT": "Theravance Biopharma — Service Agreement (2020)",
    "UnionDentalHoldingsInc_20050204_8-KA_EX-10_3345577_EX-10_Affiliate Agreement": "Union Dental Holdings — Affiliate Agreement (2005)",
    "VEONEER,INC_02_21_2020-EX-10.11-JOINT VENTURE AGREEMENT": "Veoneer Inc. — Joint Venture Agreement (2020)",
    "VITAMINSHOPPECOMINC_09_13_1999-EX-10.26-SPONSORSHIP AGREEMENT": "Vitamin Shoppe — Sponsorship Agreement (1999)",
    "WESTERN COPPER - NON-COMPETITION AGREEMENT": "Western Copper — Non-Competition Agreement",
}


def pretty_doc_name(doc_id: str) -> str:
    """Format an EDGAR/CUAD document ID into a human-friendly contract title."""
    clean = doc_id.split("/")[-1].replace(".txt", "")
    return CONTRACT_PRETTY_NAMES.get(clean, clean.replace("_", " "))


PRESETS = [
    {
        "label": "-- Choose an example, or type your own question below --",
        "query": "",
        "description": "Select an interactive demo scenario below, or type your own question.",
    },
    {
        "label": "🍕 Papa John's & Shaq: Governing Law",
        "query": "Consider the Endorsement Agreement between ABG-Shaq, LLC and Papa John's International, Inc.; What is the governing law for this contract?",
        "description": "Routes to the Papa John's contract and retrieves the exact Delaware governing law clause.",
    },
    {
        "label": "💊 Sucampo Pharma: Liability Cap",
        "query": "Consider the Strategic Alliance Agreement between Sucampo Pharmaceuticals, Inc., Sucampo Pharma, LLC, and R-Tech Ueno, Ltd.; Is there a cap on liability under this contract?",
        "description": "Routes to the Sucampo contract and returns its limitation-of-liability clause as the top passage.",
    },
    {
        "label": "⛽ PennTex Midstream: Expiration Date",
        "query": "Consider the Gas Transportation Agreement between PennTex North Louisiana Operating, LLC and MRD Operating LLC; What is the expiration date of this contract?",
        "description": "Returns the clause that sets how long the gas transportation agreement runs.",
    },
    {
        "label": "🔤 Fuzzy Typo Correction: 'Western Cooper'",
        "query": "Consider the Non-Competition Agreement between Western Cooper; What is the non-compete period?",
        "description": "Demonstrates automatic contract name fuzzy correction ('Western Cooper' -> 'Western Copper').",
    },
    {
        "label": "🛡️ Off-topic question: refuses",
        "query": "Who won the 2018 FIFA World Cup in Russia?",
        "description": "A question unrelated to the contracts scores below the calibrated threshold, so nothing is returned.",
    },
    {
        "label": "🚫 Clause no contract has: refuses",
        "query": "What cryptocurrency or blockchain token is used to settle payments under this contract?",
        "description": "None of the 29 contracts mentions cryptocurrency, so the question scores below the off-topic threshold and nothing is returned.",
    },
    {
        "label": "📋 No contract named: asks which one",
        "query": "What is the governing law for this contract?",
        "description": "Every contract has a governing-law clause, so without a contract name it refuses to guess and lists the closest contracts.",
    },
]


@st.cache_resource(show_spinner="Loading contracts and building the index...")
def get_pipeline(config_path: str) -> Pipeline:
    return Pipeline.from_config(config_path)


@st.cache_data
def load_summary() -> dict | None:
    try:
        return json.loads(SUMMARY_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def run_query(pipeline: Pipeline, query: str, top_k: int, document: str | None = None):
    """Thin wrapper (kept separate so tests can exercise the UI path without a browser)."""
    return pipeline.search(query, top_k=top_k, document=document)


def render_headline(summary: dict | None) -> None:
    """Headline numbers, read from artifacts/showcase/summary.json so they match the evaluation."""
    if not summary:
        st.caption("Evaluation summary not found: run `python scripts/build_showcase.py`.")
        return
    t = summary["test"]
    f, b, a = t["final"], t["baseline"], t["final"]["abstention"]
    lo, hi = t["ci95"]["recall@5"]
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Test Recall@5", f"{f['recall@5']:.0%}",
              f"+{(f['recall@5'] - b['recall@5']) * 100:.0f} pts vs baseline ({b['recall@5']:.0%})",
              help=f"Share of the correct clause text found in the top 5 passages. "
                   f"95% bootstrap CI {lo:.0%}–{hi:.0%} over {t['n_answerable']} answerable test questions.")
    m2.metric("Unanswerable questions refused", f"{a['correct_abstentions']}/{t['n_unanswerable']}",
              f"{a['false_abstentions']}/{t['n_answerable']} answerable wrongly refused", delta_color="off")
    m3.metric("Mean query time", f"{f['mean_query_ms']:.2f} ms", "CPU only, index in memory", delta_color="off")
    m4.metric("Peak memory", f"{f['peak_rss_mib']:.0f} MB", "fits a 512 MB free instance", delta_color="off")
    st.caption(
        f"Test split: {t['n_answerable']} answerable + {t['n_unanswerable']} unanswerable questions, a small sample "
        f"(Recall@5 95% CI {lo:.0%}–{hi:.0%}). The split was evaluated {t['test_runs_logged']} times during "
        "development, so these are optimistic estimates; details in the Benchmarks tab."
    )


def _open_in_explorer(document_id: str, start: int, end: int) -> None:
    st.session_state["browse_doc"] = document_id
    st.session_state["browse_span"] = (document_id, start, end)
    st.session_state["explorer_hint"] = document_id


def render_search_tab(pipeline: Pipeline, top_k: int, document: str | None) -> None:
    """Interactive search tab. Its early `return`s end only this function, so the other tabs still render."""
    preset_labels = [p["label"] for p in PRESETS]
    selected_preset_label = st.selectbox(
        "💡 Example queries",
        preset_labels,
        index=0,
        help="Pick an example to fill in the question: normal retrieval, typo tolerance, or a refusal."
    )
    selected_preset = next(p for p in PRESETS if p["label"] == selected_preset_label)

    if selected_preset["description"]:
        st.info(f"**Scenario:** {selected_preset['description']}")

    # Form: keeping text_area[0] and button[0] as first elements for automated testing compatibility
    with st.form("search"):
        query = st.text_area(
            "Ask a question about the contracts",
            value=selected_preset["query"],
            height=100,
            placeholder="e.g. Consider the ... Agreement between X and Y; What restrictions apply to sublicensing?\n\nTip: Or pick a contract in the sidebar to ask direct questions like 'What is the governing law?'",
            help="Type a question using the 'Consider the <Contract>; <Question>' syntax, or select a contract from the sidebar to query directly."
        )
        submitted = st.form_submit_button("Search Evidence", type="primary")

    with st.expander("ℹ️ Why do I have to name the contract?"):
        st.markdown(
            "Most questions (\"What is the governing law?\") are asked of a **specific** contract, and all 29 "
            "contracts contain a clause that would match. Without the contract's name the system would have to "
            "guess which one you mean, so it refuses instead and suggests the closest contracts. Name it in the "
            "question (`Consider the <Agreement> between <A> and <B>; <question>`, small typos are corrected) or "
            "pick it under **Contract Target** in the sidebar."
        )

    if submitted:
        if not query.strip():
            st.warning("Please enter a question.")
            return
        try:
            t0 = time.perf_counter()
            res = run_query(pipeline, query, top_k, document)
            elapsed_ms = (time.perf_counter() - t0) * 1000
        except PipelineError as e:
            st.error(str(e))
            return
        except Exception as e:  # pragma: no cover
            st.error(f"Search failed ({type(e).__name__}).")
            return
        # Kept so the results survive the rerun when a result's button is clicked.
        st.session_state["last_search"] = (res, elapsed_ms)
        st.session_state.pop("explorer_hint", None)

    if "last_search" not in st.session_state:
        return
    res, elapsed_ms = st.session_state["last_search"]

    if st.session_state.get("explorer_hint"):
        st.info(f"Opened **{pretty_doc_name(st.session_state['explorer_hint'])}** with the passage highlighted: "
                "switch to the **📄 Contract Explorer** tab above.")

    st.markdown(f"**Query:** {res.query}")
    if res.document_filter:
        st.caption(f"Restricted to contract: {pretty_doc_name(res.document_filter)}")
    if res.contract_correction:
        st.info(res.correction_text())

    if res.abstention_reason == "off_topic":
        st.warning(
            f"🛡️ **Refused: off-topic question** ({elapsed_ms:.2f} ms)  \n"
            f"Nothing in the indexed contracts matches this question ({res.signal_text()}).  \n"
            "*The score is below a threshold calibrated on the train split, so no passage is returned.*"
        )
        return

    if res.abstention_reason == "contract_not_identified":
        st.warning(
            f"📋 **Refused: which contract?** ({elapsed_ms:.2f} ms)  \n"
            "The question does not name a contract, and none was selected in the sidebar. "
            "Name it in the question (`Consider the <Agreement> between <A> and <B>; <question>`) or select a contract from the sidebar."
        )
        if res.contract_candidates:
            st.markdown("**Closest matching indexed contracts:**")
            for c in res.contract_candidates:
                st.markdown(f"- **{pretty_doc_name(c)}** (`{c}`)")
        return

    if res.abstained:
        st.warning(
            f"🛡️ **Refused: not enough evidence** ({elapsed_ms:.2f} ms)  \n"
            f"No passage scored above the train-calibrated threshold (reason: `{res.abstention_reason}`; {res.signal_text()}).  \n"
            "*Returning nothing is safer than returning a weak match the reader might trust.*"
        )
        if res.contract_candidates:
            st.markdown("Did you mean:\n" + "\n".join(f"- `{pretty_doc_name(c)}`" for c in res.contract_candidates))
        return

    st.success(f"✅ Found {len(res.passages)} passage(s) in {elapsed_ms:.2f} ms  ({res.signal_text()})")

    for p in res.passages:
        with st.container(border=True):
            c_rank, c_score, c_offsets = st.columns([1, 2, 2])
            c_rank.markdown(f"### Rank #{p['rank']}")

            rr = (f" • rerank `{p['rerank_score']:.4f}`" if p.get("rerank_score") is not None else "")
            bm25_r = f"BM25 rank {p['bm25_rank']}" if "bm25_rank" in p else ""
            c_score.metric("Evidence Score", f"{p['score']:.4f}", f"{bm25_r}{rr}")

            span_len = p["end_offset"] - p["start_offset"]
            c_offsets.metric("Source Offsets", f"[{p['start_offset']}, {p['end_offset']})", f"{span_len:,} chars")

            st.markdown(f"**Contract:** `{pretty_doc_name(p['document_id'])}`")
            st.text(p["text"])

            full_doc = pipeline.documents.get(p["document_id"], "")
            if full_doc:
                with st.expander("🔍 View surrounding context in source document (±250 characters)"):
                    ctx_start = max(0, p["start_offset"] - 250)
                    ctx_end = min(len(full_doc), p["end_offset"] + 250)
                    before = full_doc[ctx_start:p["start_offset"]]
                    matched = full_doc[p["start_offset"]:p["end_offset"]]
                    after = full_doc[p["end_offset"]:ctx_end]
                    st.markdown(
                        f"...{html.escape(before)}"
                        f"<mark style='background-color: #ffeb3b; color: black; padding: 2px 4px; border-radius: 3px; font-weight: bold;'>{html.escape(matched)}</mark>"
                        f"{html.escape(after)}...",
                        unsafe_allow_html=True
                    )
                st.button("📄 Open in Contract Explorer", key=f"open_{p['rank']}", on_click=_open_in_explorer,
                          args=(p["document_id"], p["start_offset"], p["end_offset"]))


def render_contract_viewer(text: str, span: tuple[int, int] | None) -> None:
    """Whole contract in a scrollable box; a highlighted span is scrolled into view."""
    if span:
        s, e = span
        body = (f"{html.escape(text[:s])}<mark id='hit'>{html.escape(text[s:e])}</mark>{html.escape(text[e:])}")
    else:
        body = html.escape(text)
    # Contract text is HTML-escaped above, so only our own markup reaches the iframe.
    st.iframe(
        "<style>"
        "#box{height:560px;overflow-y:auto;white-space:pre-wrap;font:13px/1.55 ui-monospace,Menlo,Consolas,monospace;"
        "padding:14px;border:1px solid #d0d0d0;border-radius:8px;background:#fff;color:#1a1a1a;box-sizing:border-box}"
        "mark{background:#ffeb3b;color:#000;padding:1px 0;border-radius:2px}"
        "</style>"
        f"<div id='box'>{body}</div>"
        "<script>const h=document.getElementById('hit');"
        "if(h){const b=document.getElementById('box');b.scrollTop=h.offsetTop-b.clientHeight/3;}</script>",
        height=580,
    )


def render_explorer_tab(pipeline: Pipeline) -> None:
    st.subheader("Indexed Commercial Contracts")
    st.markdown("Read any of the 29 SEC EDGAR contracts in full. **Open in Contract Explorer** on a search "
                "result brings you here with that passage highlighted.")
    docs = sorted(pipeline.documents)
    if st.session_state.get("browse_doc") not in pipeline.documents:
        st.session_state["browse_doc"] = docs[0]
    browse_doc = st.selectbox(
        "Select contract to inspect:", docs, key="browse_doc",
        format_func=lambda d: f"{pretty_doc_name(d)} ({d.split('/')[-1]})"
    )
    doc_text = pipeline.documents[browse_doc]
    b1, b2, b3 = st.columns(3)
    b1.metric("Total Characters", f"{len(doc_text):,}")
    b2.metric("Approx. Word Count", f"{len(doc_text.split()):,}")
    b3.metric("Indexed Chunks", f"{sum(1 for c in pipeline.index.chunks if c.document_id == browse_doc)}")

    stored = st.session_state.get("browse_span")
    span = (stored[1], stored[2]) if stored and stored[0] == browse_doc else None
    if span:
        st.info(f"Highlighted: characters [{span[0]:,}, {span[1]:,}) from your last search.")
    render_contract_viewer(doc_text, span)


def render_benchmarks_tab(summary: dict | None) -> None:
    st.subheader("How well does it work?")
    if not summary:
        st.warning("Evaluation summary not found: run `python scripts/build_showcase.py`.")
        return
    t = summary["test"]
    f, b = t["final"], t["baseline"]
    fa, ba = f["abstention"], b["abstention"]
    ci = t["ci95"]
    rng = lambda k: f"{ci[k][0]:.2f}–{ci[k][1]:.2f}"

    st.markdown(f"""
**Data.** LegalBench-RAG-mini (CUAD subset): 29 SEC EDGAR commercial contracts and 194 benchmark questions,
each with the exact character span of the correct clause, plus 35 unanswerable questions.
Questions are split into **train** (140 answerable + 28 unanswerable) for every design decision and
threshold, and **test** ({t['n_answerable']} + {t['n_unanswerable']}) for reporting.

#### Test results

| Metric | Baseline (plain BM25) | Final (`final_v4`) | 95% CI (final) |
|---|---:|---:|---:|
| **Recall@5**: share of the correct clause text found in the top 5 | {b['recall@5']:.3f} | **{f['recall@5']:.3f}** | {rng('recall@5')} |
| **Recall@1** | {b['recall@1']:.3f} | **{f['recall@1']:.3f}** | {rng('recall@1')} |
| **Precision@5**: share of returned text that is the correct clause | {b['precision@5']:.3f} | **{f['precision@5']:.3f}** | {rng('precision@5')} |
| **Precision@1** | {b['precision@1']:.3f} | **{f['precision@1']:.3f}** | {rng('precision@1')} |
| Recall@64 | {b['recall@64']:.3f} | {f['recall@64']:.3f} | |
| Unanswerable questions correctly refused | {ba['correct_abstentions']}/{t['n_unanswerable']} | {fa['correct_abstentions']}/{t['n_unanswerable']} | |
| Answerable questions wrongly refused | {ba['false_abstentions']}/{t['n_answerable']} | {fa['false_abstentions']}/{t['n_answerable']} | |
| Passages whose offsets don't match the source | {b['offset_errors']} | {f['offset_errors']} | |

Recall@5 rises from {b['recall@5']:.2f} to {f['recall@5']:.2f}: **+{(f['recall@5'] - b['recall@5']) * 100:.0f}
percentage points, about {f['recall@5'] / b['recall@5']:.0f}×**. Confidence intervals are a 10,000-sample bootstrap
over the {t['n_answerable']} answerable test questions.

**Why precision is low.** The correct answer is usually a short span (median ≈ 320 characters), while each
returned passage is a paragraph chunk of up to 1,000 characters. Most of every returned passage is therefore
correct-but-surrounding text, which caps precision even when the right clause is found. Returning shorter
sub-passages (the `retrieval.refine` option, off in the final config) is the natural next step.

**Read these numbers with care.**
- **Small sample.** {t['n_answerable']} answerable questions: one or two questions move recall by 2–4 points, hence the wide intervals.
- **Test reuse.** The test split was evaluated {t['test_runs_logged']} times (`artifacts/test_runs.jsonl`). The final
  config was chosen on train before its first test run and nothing was tuned on test, but the numbers are not a
  fully blind estimate.
- **Few negatives.** Only {t['n_unanswerable']} unanswerable test questions, and 4 of them are refused because they
  name no contract, so {t['n_unanswerable']}/{t['n_unanswerable']} is weak evidence for the score threshold.
""")

    st.markdown("#### What each component contributes (train split only)")
    rows = summary["ablation_train"]
    full = rows[0]
    lines = ["| Configuration | Recall@1 | Recall@5 | Δ Recall@5 |", "|---|---:|---:|---:|"]
    for r in rows:
        d = (r["recall@5"] - full["recall@5"]) * 100
        delta = "" if r is full else ("no change" if abs(d) < 0.05 else f"{d:+.1f} pts")
        name = f"**{r['variant']}**" if r is full else r["variant"]
        lines.append(f"| {name} | {r['recall@1']:.3f} | {r['recall@5']:.3f} | {delta} |")
    st.markdown("\n".join(lines))
    st.caption(
        "Each row switches one component off and re-runs the train split; the test split is never used for this. "
        "Overlap trimming and typo correction do not change benchmark recall: trimming removes duplicate overlapping "
        "passages from what the user sees, and every benchmark question spells its contract correctly, while real users don't."
    )

    st.markdown("#### Why not a neural reranker or an LLM?")
    lines = ["| Second stage (test split) | Recall@1 | Recall@5 | Time per query | Peak memory |", "|---|---:|---:|---:|---:|"]
    for r in summary["second_stage_test"]:
        ms = r["mean_query_ms"]
        when = f"{ms:.2f} ms" if ms < 1000 else f"{ms / 1000:.1f} s"
        lines.append(f"| {r['variant']} | {r['recall@1']:.3f} | {r['recall@5']:.3f} | {when} | {r['peak_rss_mib']:,.0f} MB |")
    st.markdown("\n".join(lines))
    st.caption(
        "Both rerankers were rejected on the train split before these test runs and are reported for completeness. "
        "They lowered Recall@1 and Recall@5 on these contracts while adding seconds of latency and gigabytes of memory; "
        "the LLM verifier changed no result. Time for the verifier is per verified query. Details: REPORT.md §12–§14."
    )

    st.markdown("#### Retrieval pipeline")
    st.code("""
Query: "Consider the <Agreement> between <Party A> and <Party B>; <Question>"
  │
  ├── 1. Contract identification & routing
  │      Splits the contract preamble from the question; fixes small typos in the contract name
  │      Ranks the 29 contracts by title + first 3,000 chars and keeps the best one
  │      (or uses the contract picked in the sidebar)
  │
  ├── 2. Query refinement
  │      Ranks with the question only; drops generic words ("agreement", "clause", "hereunder", ...)
  │      Adds clause-vocabulary synonyms at 0.5× weight
  │
  ├── 3. BM25 ranking
  │      Okapi BM25 (k1=1.5, b=0.75) over paragraph chunks (≤1,000 chars, 300-char overlap)
  │      Trims passages that overlap a higher-ranked one, so text is not shown twice
  │
  ├── 4. Calibrated refusal (thresholds set on the train split only)
  │      No contract named:   best match over all contracts < 0.213 → "off-topic"
  │      Contract identified: normalised BM25 score of the full query < 0.274 → "not enough evidence"
  │
  └── 5. Verbatim output
         Each passage is document[start:end] of the original text, with its offsets
""", language="text")


def main() -> None:
    st.set_page_config(
        page_title="Contract Intelligence Assistant (CIA)",
        page_icon="⚖️",
        layout="wide",
        initial_sidebar_state="expanded",
    )

    try:
        pipeline = get_pipeline(CONFIG)
    except PipelineError as e:
        st.error(f"Data/index not available: {e}")
        st.info("Run `python -m src.cli prepare-data --source <legalbench-rag root>` first.")
        return
    except Exception as e:  # pragma: no cover - surfaced to the user without a traceback dump
        st.error(f"Could not load the pipeline ({type(e).__name__}). Check the config file: {CONFIG}")
        return
    summary = load_summary()

    st.title("⚖️ Contract Intelligence Assistant (CIA)")
    st.markdown(
        "**Finds the clause in a commercial contract that answers your question, or says it can't.**  \n"
        "Results are verbatim passages with their character offsets in the source contract. Nothing is "
        "generated, so every answer can be checked against the original text."
    )
    render_headline(summary)
    st.caption(DISCLAIMER)

    # Sidebar Controls
    with st.sidebar:
        st.header("⚙️ Engine Controls")
        st.markdown(f"**Configuration:** `{pipeline.cfg.get('name')}` ({pipeline.cfg.get('status')})")
        st.markdown(f"**Indexed Contracts:** {len(pipeline.documents)}  \n**Total Chunks:** {len(pipeline.index.chunks)}")
        st.divider()

        top_k = st.slider("Passages to return (top-k)", 1, 20, 5)

        auto = "Auto-detect from question (Benchmark Mode)"
        doc_choice = st.selectbox(
            "Contract Target",
            [auto] + sorted(pipeline.documents),
            format_func=lambda d: d if d == auto else pretty_doc_name(d),
            help="Leave on Auto-detect for 'Consider the <Contract>; <Question>' queries, or pick a contract to query directly in plain English."
        )
        document = None if doc_choice == auto else doc_choice

        if document:
            st.success(f"**Target:** {pretty_doc_name(document)}")
            st.caption("You can now enter natural questions without the benchmark preamble!")

        st.divider()
        with st.expander("📚 All 29 Indexed Contracts"):
            for d in sorted(pipeline.documents):
                st.markdown(f"- **{pretty_doc_name(d)}**  \n  `{d.split('/')[-1]}`")

    # Tabs for Product Exploration
    tab_search, tab_browse, tab_architecture = st.tabs([
        "🔍 Interactive Clause Search",
        "📄 Contract Explorer",
        "📊 Benchmarks & Architecture"
    ])

    with tab_search:
        render_search_tab(pipeline, top_k, document)

    with tab_browse:
        render_explorer_tab(pipeline)

    with tab_architecture:
        render_benchmarks_tab(summary)


if __name__ == "__main__":
    main()
