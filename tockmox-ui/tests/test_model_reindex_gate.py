# SPDX-License-Identifier: Apache-2.0
"""The re-index gate: a served embedding promotion must carry a re-index plan. Changing the embedding model behind a
served name silently breaks search over documents already indexed, so the gate refuses the promotion until the plan is
on record. Pure functions, no network."""
from tests.models_support import world
from app import models as ml

MODEL = "example-embed-4b-q8"
PLAN = {"indexes": ["documents"], "corpusSize": 1200, "estimatedMinutes": 30}


def embed_record(klass="embed", **kw):
    """A promotion record that passes the evidence gate (one passing comparison), so only the re-index check can fail."""
    return {"alias": "local-embed", "from": MODEL, "class": klass, "required": 1, **kw,
            "evidence": [{"path": "evals/verdicts/r1.json", "sha256": "a" * 64, "runId": "r1", "date": "2026-10-07",
                          "verdict": "pass", "grader": "rule"}]}


def promoted_with(promotion):
    lc, inv = world()
    e = lc.by_model(MODEL)
    return ml.merge(lc, ml.Lifecycle([ml.replace(e, promotion=promotion)])), inv


def test_an_embed_promotion_with_no_reindex_plan_is_a_problem():
    lc, inv = promoted_with(embed_record())
    problems = ml.check_promotions(lc, inv)
    assert any("local-embed" in p and "re-index plan" in p for p in problems)


def test_an_embed_promotion_with_a_reindex_plan_passes():
    lc, inv = promoted_with(embed_record(reindex=PLAN))
    assert ml.check_promotions(lc, inv) == []


def test_another_class_with_no_reindex_plan_passes():
    lc, inv = promoted_with(embed_record(klass="chat"))
    assert ml.check_promotions(lc, inv) == []
