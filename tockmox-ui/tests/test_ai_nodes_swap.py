# SPDX-License-Identifier: Apache-2.0
"""The swap half of the ai-node renderer: a `swap` block in ai-node.yaml and a window.yaml -> desired.yaml's `swap`.

What these prove: a site with no swap block renders what it always did; a candidate on a slot is never an always-on
instance; each refusal the contract names fires, by name; the openings cut protected times out, in UTC, across a
change of clocks. What they do not prove: that a node opens and closes a window (ai-node/tests/unit/test_swap.py).
Run from tockmox-ui/: python -m pytest tests
"""
import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from app import ai_nodes as an  # noqa: E402
from test_ai_nodes import FIX, make_site, node_of, refusal, render_text, route_of  # noqa: E402

CAND = "example-org/Example-95B-4bit"
REV = "00000000000000000000000000000000000000aa"


def window(**over):
    return {"schema": "tockmox.ai-node.window/v1", "id": "w-20270104-a", "route": "local-large-next", "stop": ["mlx-lm-8080"],
            "memoryGuardGiB": 84, "earliest": "2027-01-04", "latest": "2027-01-08", "maxMinutes": 240, **over}


def swap_site(tmp_path, *, values=None, ai=None, book=True, **over):
    """The fixture site plus two omlx slots, a candidate route on the first and (book) a window for it."""
    def v(d):
        node_of(d)["endpoints"] += [{"id": f"omlx-{p}", "engine": "omlx", "url": f"http://192.0.2.10:{p}"} for p in (8084, 8085)]
        d["inferenceNodes"]["routes"].append({"alias": "local-large-next", "node": "example-mac", "endpoint": "omlx-8084",
                                              "model": CAND, "params": {"max_input_tokens": 98304}})
        d["modelLifecycle"]["catalog"].append({"id": "example-95b", "model": CAND, "stage": "candidate",
                                               "source": {"kind": "huggingface", "ref": CAND, "revision": REV}})
        if values:
            values(d)

    def a(d):
        d["swap"] = {"timezone": "Etc/UTC", "slots": ["omlx-8084", "omlx-8085"], "mayStop": ["mlx-lm-8080"],
                     "hours": {"start": "22:00", "end": "06:00"},
                     "protected": [{"name": "morning-report", "days": ["mon", "tue", "wed", "thu", "fri"], "start": "05:30",
                                    "end": "07:00", "needs": ["mlx-lm-8080"]}]}
        d["engines"]["mlx-lm"]["worstCaseGiB"] = {"mlx-lm-8080": 60, "mlx-lm-8082": 50}
        d["engines"]["ollama"]["worstCaseGiB"] = {"ollama-11434": 40}
        if ai:
            ai(d)
    root = make_site(tmp_path, v, a)
    if book:
        (root / "ai-nodes/example-mac/window.yaml").write_text(yaml.safe_dump(window(**over), sort_keys=False))
    return root


def test_no_swap_block_means_not_one_byte_changes():
    text, d = render_text(FIX)
    assert text == (FIX / "ai-nodes/example-mac/desired.yaml").read_text() and "swap" not in d


def test_a_booked_window_renders_the_contract(tmp_path):
    text, d = render_text(swap_site(tmp_path))
    assert yaml.safe_load(text) == d and list(d)[-1] == "swap"
    s = d["swap"]
    assert s["slotPorts"] == [8084, 8085]
    assert s["limits"] == {"memoryUsedPercent": 92, "swapUsedGiB": 2, "strikes": 3}
    assert (s["idleCloseMinutes"], s["restoreMinutes"]) == (20, 15)
    w = s["window"]
    assert w["instance"] == {
        "id": "omlx-8084", "engine": "omlx", "port": 8084, "gateway": "eval", "auth": {"secretRef": None},
        "models": [{"model": CAND, "artifact": {"kind": "huggingface", "ref": CAND, "revision": REV},
                    "aliases": ["local-large-next"], "contextTokens": 98304}]}
    assert (w["id"], w["memoryGuardGiB"], w["stop"], w["maxMinutes"]) == ("w-20270104-a", 84, ["mlx-lm-8080"], 240)
    # Monday to Friday nights; Saturday's morning is not protected
    assert w["openings"] == [{"notBefore": f"2027-01-{n:02d}T22:00:00Z", "restoredBy": f"2027-01-{n + 1:02d}T05:30:00Z"}
                             for n in (4, 5, 6, 7)] + [{"notBefore": "2027-01-08T22:00:00Z", "restoredBy": "2027-01-09T06:00:00Z"}]


def test_a_candidate_is_never_an_always_on_instance_and_is_downloaded_by_day(tmp_path):
    _, d = render_text(swap_site(tmp_path))
    assert [i["id"] for i in d["instances"]] == ["mlx-lm-8080", "mlx-lm-8082", "ollama-11434"]
    assert CAND in [m["model"] for m in d["modelsPresent"]]


def test_the_firewall_holds_every_slot_port_with_and_without_a_window(tmp_path):
    _, booked = render_text(swap_site(tmp_path / "a"))
    _, free = render_text(swap_site(tmp_path / "b", book=False, values=lambda d: d["inferenceNodes"]["routes"].pop()))
    assert free["swap"]["window"] is None
    assert booked["firewall"] == free["firewall"]
    assert free["firewall"]["enginePorts"] == [8080, 8082, 8084, 8085, 11434]


def test_a_production_route_takes_the_slot(tmp_path):
    def promote(d):
        route_of(d, "local-large-next")["alias"] = "local-large"
    _, d = render_text(swap_site(tmp_path, values=promote, book=False))
    assert [i["id"] for i in d["instances"]] == ["mlx-lm-8080", "mlx-lm-8082", "ollama-11434", "omlx-8084"]
    assert d["swap"]["window"] is None and d["firewall"]["enginePorts"] == [8080, 8082, 8084, 8085, 11434]


def _needs_key(d):
    node_of(d)["endpoints"][-2]["auth"] = {"secretRef": "a-key"}


def _llama_slot(d):
    node_of(d)["endpoints"][-2]["engine"] = "llama-server"


def _same_repo(d):
    d["modelLifecycle"]["catalog"][-1]["source"] = {"kind": "huggingface", "ref": "mlx-community/Example-27B-8bit", "revision": REV}


def _wrong_port(d):
    node_of(d)["endpoints"][-1]["url"] = "http://192.0.2.10:8084"


@pytest.mark.parametrize("name,kw", [
    ("window-route-not-next", {"route": "local-medium"}),
    ("window-route-not-on-slot", {"route": "local-medium-next"}),
    ("window-route-not-on-slot", {"route": "no-such-next"}),
    ("candidate-without-window", {"book": False}),
    ("candidate-without-window", {"route": "local-medium-next"}),
    ("stop-not-allowed", {"stop": ["mlx-lm-8082"]}),
    ("stop-not-running", {"stop": ["omlx-8085"]}),
    ("engine-cannot-swap", {"stop": ["ollama-11434"]}),
    ("engine-cannot-swap", {"values": _llama_slot}),
    ("engine-needs-key", {"values": _needs_key}),
    ("candidate-repo-in-use", {"values": _same_repo}),
    ("window-over-seven-nights", {"latest": "2027-01-11"}),
    ("no-opening-left", {"latest": "2027-01-03"}),
    ("no-opening-left", {"earliest": "2027-02-30"}),
    ("no-opening-left", {"maxMinutes": 481}),
    ("no-opening-left", {"maxMinutes": 30}),
    ("no-opening-left", {"ai": lambda d: d["swap"]["protected"].append({"name": "all-night", "start": "21:00", "end": "07:00"})}),
    ("slot-shares-port", {"values": _wrong_port}),
    ("guard-too-big", {"memoryGuardGiB": 135}),
    ("guard-too-big", {"ai": lambda d: d["engines"]["ollama"].pop("worstCaseGiB")}),
    ("unknown-endpoint", {"ai": lambda d: d["swap"]["mayStop"].append("mlx-lm-9999")}),
    ("unknown-timezone", {"ai": lambda d: d["swap"].update(timezone="Mars/Olympus")}),
    ("window-without-swap", {"ai": lambda d: d.pop("swap")}),
    ("window-schema", {"id": "tonight"}),
    ("window-schema", {"extra": 1}),
    ("schema", {"ai": lambda d: d["swap"].update(mayStart=[])}),
])
def test_refusals_by_name(tmp_path, name, kw):
    assert name in refusal(swap_site(tmp_path, **kw)).names


def test_the_guard_that_just_fits_is_accepted(tmp_path):
    assert render_text(swap_site(tmp_path, memoryGuardGiB=134))[1]["swap"]["window"]["memoryGuardGiB"] == 134


def test_a_live_omlx_engine_left_running_can_say_its_worst_case(tmp_path):
    """After a promotion the slot's engine is a live one, and the next window runs on the other slot beside it."""
    def two(d):
        route_of(d, "local-large-next").update(alias="local-large")
        d["inferenceNodes"]["routes"].append({"alias": "local-other-next", "node": "example-mac", "endpoint": "omlx-8085", "model": "example-org/Other"})
        d["modelLifecycle"]["catalog"].append({"id": "other", "model": "example-org/Other", "stage": "candidate",
                                               "source": {"kind": "huggingface", "ref": "example-org/Other", "revision": REV}})

    def ai(gib):
        return lambda d: d["engines"].setdefault("omlx", {}).update(worstCaseGiB={"omlx-8084": gib})
    _, d = render_text(swap_site(tmp_path / "a", values=two, ai=ai(100), route="local-other-next", memoryGuardGiB=30))
    assert d["swap"]["window"]["instance"]["id"] == "omlx-8085" and "omlx-8084" in [i["id"] for i in d["instances"]]
    assert "guard-too-big" in refusal(swap_site(tmp_path / "b", values=two, ai=ai(105), route="local-other-next", memoryGuardGiB=30)).names


def test_an_unquoted_date_is_read_as_written(tmp_path):
    root = swap_site(tmp_path)
    p = root / "ai-nodes/example-mac/window.yaml"
    p.write_text(p.read_text().replace("'", ""))
    assert len(render_text(root)[1]["swap"]["window"]["openings"]) == 5


def test_a_protected_time_that_needs_only_running_engines_does_not_cut(tmp_path):
    def other(d):
        d["swap"]["protected"][0]["needs"] = ["mlx-lm-8082"]
    _, d = render_text(swap_site(tmp_path, ai=other))
    assert {o["restoredBy"][11:] for o in d["swap"]["window"]["openings"]} == {"06:00:00Z"}


def test_a_protected_time_in_the_middle_leaves_the_longer_piece(tmp_path):
    def middle(d):
        d["swap"]["protected"] = [{"name": "backup", "start": "23:30", "end": "00:30"}]
    _, d = render_text(swap_site(tmp_path, ai=middle, latest="2027-01-04"))
    assert d["swap"]["window"]["openings"] == [{"notBefore": "2027-01-05T00:30:00Z", "restoredBy": "2027-01-05T06:00:00Z"}]


def test_local_time_follows_a_change_of_clocks(tmp_path):
    def berlin(d):
        d["swap"].update(timezone="Europe/Berlin", protected=[])
    _, d = render_text(swap_site(tmp_path, ai=berlin, earliest="2027-03-26", latest="2027-03-28"))
    assert d["swap"]["window"]["openings"] == [
        {"notBefore": "2027-03-26T21:00:00Z", "restoredBy": "2027-03-27T05:00:00Z"},
        {"notBefore": "2027-03-27T21:00:00Z", "restoredBy": "2027-03-28T04:00:00Z"},     # the clocks went forward
        {"notBefore": "2027-03-28T20:00:00Z", "restoredBy": "2027-03-29T04:00:00Z"}]


def test_the_hash_covers_the_window_and_a_changed_window_is_stale(tmp_path):
    root = swap_site(tmp_path)
    site = an.load_site(root)
    an.write_desired(site, "example-mac", an.render(site, "example-mac")[0])
    assert [r.status for r in an.check(root)] == ["OK"]
    (root / "ai-nodes/example-mac/window.yaml").write_text(yaml.safe_dump(window(id="w-20270104-b")))
    r = an.check(root)[0]
    assert r.status == "STALE" and "inputs changed" in r.reason


def test_the_renderer_does_not_read_the_clock(tmp_path):
    _, d = render_text(swap_site(tmp_path, earliest="2001-01-01", latest="2001-01-02"))
    assert d["swap"]["window"]["openings"][0]["notBefore"] == "2001-01-01T22:00:00Z"


def test_the_node_accepts_what_the_renderer_writes(tmp_path):
    """The node checks desired.yaml with its own small validator; a keyword it does not know would be a refusal there."""
    import importlib.util
    repo = Path(__file__).resolve().parents[2]
    spec = importlib.util.spec_from_file_location("tockmox_filters", repo / "ai-node/playbooks/filter_plugins/tockmox.py")
    f = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(f)
    root = swap_site(tmp_path)
    _, d = render_text(root)
    schemas = repo / "ai-node/schema"
    assert f.tockmox_schema_errors(d, (schemas / "desired.v1.schema.json").read_text()) == []
    ai = an.load_authored((root / "ai-nodes/example-mac/ai-node.yaml").read_text(), "x")
    assert f.tockmox_schema_errors(ai, (schemas / "ai-node.v1.schema.json").read_text()) == []
    d["swap"]["window"]["extra"] = 1
    assert f.tockmox_schema_errors(d, (schemas / "desired.v1.schema.json").read_text()) != []
