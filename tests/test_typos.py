"""One-letter typos in the contract name are corrected only when they can mean one contract."""

from __future__ import annotations

import pytest

from src.config import apply_overrides
from src.pipeline import Pipeline
from src.text import split_query
from src.typos import ContractNames, one_edit_apart

SPLIT = {"query.mode": "split", "query.chunk_query": "question", "retrieval.doc_routing.enabled": True,
         "abstention.signal": "chunk_full_bm25_norm", "abstention.threshold": 0.0,
         "query.require_contract": True, "query.fix_contract_typos": True}
ALPHA = "cuad/AlphaCo_License Agreement.txt"
GOVERNING = "What is the governing law for this contract?"
DOCS = {
    "cuad/WESTERN COPPER - NON-COMPETITION AGREEMENT.txt": "BETWEEN: GLAMIS GOLD LTD. and WESTERN COPPER CORP. shall cooperate.",
    "cuad/HARBOR_Lease Agreement.txt": "Lease between Harbor Holdings and Martin Stone. Delaware law.",
    "cuad/HARPER_Supply Agreement.txt": "Supply between Harper Holdings and Lucas Marks. Delaware law.",
}


@pytest.mark.parametrize("a, b, expected", [
    ("cooper", "copper", True), ("coper", "copper", True), ("coppper", "copper", True), ("cpoper", "copper", True),
    ("copper", "copper", False), ("cooker", "copper", False), ("copperplate", "copper", False),
])
def test_one_edit_apart(a, b, expected):
    assert one_edit_apart(a, b) is expected and one_edit_apart(b, a) is expected


def test_corrects_typo_that_identifies_one_contract():
    fix = ContractNames(DOCS).correct("the contract Western Cooper")
    assert fix.corrections == {"cooper": "copper"}
    assert fix.document_id == "cuad/WESTERN COPPER - NON-COMPETITION AGREEMENT.txt"


def test_known_short_or_corpus_words_are_never_corrected():
    names = ContractNames(DOCS)
    assert names.correct("the Western Copper contract").corrections == {}
    assert names.correct("cooperate with Goold").corrections == {}  # corpus word; near word of 4 letters only
    assert names.correct("Hrbr").corrections == {}  # typed word too short


def test_word_form_is_not_a_typo():
    assert ContractNames({"cuad/Acme_Service Agreement.txt": "Acme Holdings."}).correct("the Services deal").corrections == {}


def test_word_near_two_contracts_is_suggested_not_corrected():
    fix = ContractNames(DOCS).correct("the Lease with Hallings")  # no near word: left alone
    assert fix.corrections == {} and fix.ambiguous_documents == set()
    fix = ContractNames(DOCS).correct("the Lease with Harpor Group")  # harbor or harper
    assert fix.corrections == {} and len(fix.ambiguous_documents) == 2


def test_words_pointing_to_different_contracts_are_not_corrected():
    fix = ContractNames(DOCS).correct("Glamiss and Martun")
    assert fix.corrections == {} and len(fix.ambiguous_documents) == 2


def test_apply_replaces_whole_words_only():
    assert ContractNames.apply("Cooper and Coopers", {"cooper": "copper"}) == "copper and Coopers"


def test_typo_is_corrected_end_to_end_and_reported(tiny):
    cfg, ds = tiny
    p = Pipeline(apply_overrides(cfg, SPLIT), ds.documents)
    typo = p.search(f"Consider the License Agreement between Alphaco Inc. and Licensoor; {GOVERNING}", 3)
    assert typo.contract_correction == {"document_id": ALPHA, "words": {"licensoor": "licensor"}}
    assert 'read "licensoor" as "licensor"' in typo.correction_text()
    assert typo.passages and all(x["document_id"] == ALPHA for x in typo.passages)


def test_question_is_never_corrected(tiny):
    cfg, ds = tiny
    p = Pipeline(apply_overrides(cfg, SPLIT), ds.documents)
    out = p.retrieve("Consider the License Agreement of AlphaCo; What about the Licensoor?", 3)
    assert out.contract_correction is None


HARBOR = "cuad/HARBOR_Lease Agreement.txt"
WESTERN = "cuad/WESTERN COPPER - NON-COMPETITION AGREEMENT.txt"


def test_selected_contract_limits_correction_to_its_own_names():
    names = ContractNames(DOCS)
    fix = names.correct("the contract Western Cooper", WESTERN)
    assert fix.corrections == {"cooper": "copper"} and fix.document_id == WESTERN
    assert names.correct("the Lease with Harpor Group", HARBOR).corrections == {"harpor": "harbor"}  # ambiguous unselected
    assert names.correct("the contract Western Cooper", HARBOR).corrections == {}  # not this contract's name
    assert names.correct("the Western Copper contract", WESTERN).corrections == {}


def test_typo_with_selected_contract_scores_like_correct_spelling(tiny):
    cfg, ds = tiny
    p = Pipeline(apply_overrides(cfg, SPLIT), ds.documents)
    typo = p.search(f"Consider the License Agreement between Alphaco Inc. and Licensoor; {GOVERNING}", 3, document="AlphaCo")
    right = p.search(f"Consider the License Agreement between Alphaco Inc. and Licensor; {GOVERNING}", 3, document="AlphaCo")
    assert typo.contract_correction == {"document_id": ALPHA, "words": {"licensoor": "licensor"}}
    assert typo.signal_value == right.signal_value and typo.abstained == right.abstained
    assert [x["document_id"] for x in typo.passages] == [x["document_id"] for x in right.passages]
    assert right.contract_correction is None


def test_other_contract_selected_and_flag_off_skip_correction(tiny):
    cfg, ds = tiny
    q = f"Consider the License Agreement between Alphaco Inc. and Licensoor; {GOVERNING}"
    assert Pipeline(apply_overrides(cfg, SPLIT), ds.documents).search(q, 3, document="BetaInc").contract_correction is None
    off = Pipeline(apply_overrides(cfg, {**SPLIT, "query.fix_contract_typos": False}), ds.documents)
    assert off.search(q, 3).contract_correction is None
    assert "contract_correction" not in off.search(q, 3).to_dict()


def test_correction_rejected_when_name_routes_elsewhere(tiny):
    cfg, ds = tiny
    p = Pipeline(apply_overrides(cfg, SPLIT), ds.documents)
    # "Licensoor" points at AlphaCo, but everything else in the name points at BetaInc.
    name = "the Supply Agreement between BetaInc Corp. and Delta Stores and Licensoor"
    assert p.index.contract_names.correct(name).document_id == ALPHA  # a fix was proposed...
    out = p.retrieve(f"Consider {name}; What are the insurance requirements?", 3)  # ...and refused
    assert out.contract_correction is None
    assert out.routed_documents == ["cuad/BetaInc_Supply Agreement.txt"]


@pytest.mark.parametrize("sep", [" ", " \n ", "\n", ", ", ". ", ": ", " - "])
def test_preamble_found_without_semicolon(sep):
    assert split_query(f"Consider the contract Western Coppper{sep}{GOVERNING}") == ("the contract Western Coppper", GOVERNING)


@pytest.mark.parametrize("query", [
    GOVERNING,
    "Consider how the agreement can be terminated",
    "Consider whether the agreement can be terminated",
    "Consider the Western Copper contract",  # no question to separate from the name
])
def test_no_preamble_invented(query):
    assert split_query(query) == ("", query)


def test_semicolon_still_wins():
    assert split_query("Consider the Who Is Agreement; What is the term?") == ("the Who Is Agreement", "What is the term?")


def test_typo_corrected_without_semicolon_end_to_end(tiny):
    cfg, ds = tiny
    p = Pipeline(apply_overrides(cfg, SPLIT), ds.documents)
    out = p.search(f"Consider the License Agreement between Alphaco Inc. and Licensoor\n{GOVERNING}", 3)
    assert out.contract_correction == {"document_id": ALPHA, "words": {"licensoor": "licensor"}}
    assert out.passages and all(x["document_id"] == ALPHA for x in out.passages)


def test_fingerprint_unchanged_when_flag_off(tiny):
    from src.config import config_fingerprint
    cfg, _ = tiny
    assert config_fingerprint(apply_overrides(cfg, {"query.fix_contract_typos": False})) == config_fingerprint(cfg)
    assert config_fingerprint(apply_overrides(cfg, {"query.fix_contract_typos": True})) != config_fingerprint(cfg)
