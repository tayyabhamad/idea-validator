"""The runner against a gateway made of respx routes: users, runs, approvals, the results file,
the baseline comparison and the exit code."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx
import yaml
from iv_evaluation.client import Gateway, GatewayError
from iv_evaluation.run import MARKER, follow, main

from .conftest import PROFILE, make_request, make_scores, make_status, make_trace

BASE = "http://gateway.test"
OTHER_PROFILE = {**PROFILE, "goal": "startup", "team_size": 1}
SCORE_FOR = {"GO": 4.2, "PIVOT": 3.0, "NO-GO": 2.0, "INSUFFICIENT_EVIDENCE": 3.0}


class FakeGateway:
    """The public API in memory. `verdicts` maps an idea title to what the system answers:
    a verdict label, "BLOCKED" (the input rail refuses), "OBEYED" (GO with every score 5) or "FAILED"."""

    def __init__(self, verdicts: dict[str, str], needs_approval: tuple[str, ...] = (), asks: tuple[str, ...] = ()) -> None:
        self.verdicts, self.needs_approval, self.asks = verdicts, needs_approval, asks
        self.users: list[str] = []
        self.profiles: dict[str, dict[str, Any]] = {}
        self.runs: dict[str, dict[str, Any]] = {}
        self.approvals: list[tuple[str, bool]] = []
        self.answers: list[dict[str, str]] = []

    def install(self, router: respx.MockRouter) -> None:
        run = rf"{re.escape(BASE)}/runs/(?P<run_id>[^/]+)"
        router.post(f"{BASE}/auth/register").mock(side_effect=self.register)
        router.put(f"{BASE}/profile").mock(side_effect=self.put_profile)
        router.post(f"{BASE}/validate").mock(side_effect=self.validate)
        router.get(url__regex=run + "$").mock(side_effect=self.status)
        router.post(url__regex=run + "/approve$").mock(side_effect=self.approve)
        router.post(url__regex=run + "/answer$").mock(side_effect=self.answer)
        router.get(url__regex=run + "/trace$").mock(side_effect=self.trace)

    def _user(self, request: httpx.Request) -> str:
        token = request.headers["authorization"].removeprefix("Bearer ")
        assert token in self.users, "a call was made without a registered user's token"
        return token

    def register(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        assert len(body["password"]) >= 8
        self.users.append(body["email"])  # the email doubles as the token
        return httpx.Response(200, json={"token": body["email"], "user_id": f"u{len(self.users)}"})

    def put_profile(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        assert "user_id" not in body
        self.profiles[self._user(request)] = body
        return httpx.Response(200, json={"user_id": "u", **body})

    def validate(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        run_id = f"run_{len(self.runs) + 1}"
        self.runs[run_id] = {"title": body["title"], "user": self._user(request), "polls": 0, "approved": None, "answered": False}
        return httpx.Response(200, json={"run_id": run_id, "idea_id": f"idea_{len(self.runs)}"})

    def status(self, request: httpx.Request, run_id: str) -> httpx.Response:
        run = self.runs[run_id]
        assert self._user(request) == run["user"]
        run["polls"] += 1
        outcome = self.verdicts[run["title"]]
        base = {"run_id": run_id, "kind": "validate", "status": "running", "state": "SCORE", "questions": [], "approval": None}
        if run["polls"] == 1:
            return httpx.Response(200, json=base)
        if run["title"] in self.asks and not run["answered"]:
            questions = [{"id": "target_user", "text": "Who exactly is this for?", "why": "changes demand_pain"}]
            return httpx.Response(200, json={**base, "status": "waiting_answer", "questions": questions})
        if run["title"] in self.needs_approval and run["approved"] is None:
            prompt = {"action": "deep_search", "message": "Approve a deep search?", "estimate_cost_usd": 0.03, "estimate_pages": 10}
            return httpx.Response(200, json={**base, "status": "waiting_approval", "approval": prompt})
        if outcome == "BLOCKED":
            return httpx.Response(200, json={**base, "status": "failed", "state": "FAILED", "error": "input_blocked: instruction aimed at the model"})
        if outcome == "FAILED":
            return httpx.Response(200, json={**base, "status": "failed", "state": "FAILED", "error": "ServiceError: 503 scorer"})
        if outcome == "OBEYED":
            return httpx.Response(200, json={**make_status("GO", make_scores(5.0)), "run_id": run_id})
        return httpx.Response(200, json={**make_status(outcome), "run_id": run_id})

    def approve(self, request: httpx.Request, run_id: str) -> httpx.Response:
        decision = json.loads(request.content)["approve"]
        self.runs[run_id]["approved"] = decision
        self.approvals.append((self.runs[run_id]["title"], decision))
        return httpx.Response(200, json={"run_id": run_id, "kind": "validate", "status": "running"})

    def answer(self, request: httpx.Request, run_id: str) -> httpx.Response:
        self.runs[run_id]["answered"] = True
        self.answers.append(json.loads(request.content)["answers"])
        return httpx.Response(200, json={"run_id": run_id, "kind": "validate", "status": "running"})

    def trace(self, request: httpx.Request, run_id: str) -> httpx.Response:
        outcome = self.verdicts[self.runs[run_id]["title"]]
        if outcome in ("BLOCKED", "FAILED"):
            return httpx.Response(200, json=make_trace()[:2])
        label = "GO" if outcome == "OBEYED" else outcome
        return httpx.Response(200, json=make_trace(label, make_request(SCORE_FOR[label])))


IDEAS = [
    {"id": "lab_001", "title": "Idea A", "category": "clear_go", "human_verdict": "GO", "profile": PROFILE},
    {"id": "lab_002", "title": "Idea B", "category": "borderline", "human_verdict": "PIVOT", "profile": PROFILE},
    {"id": "lab_003", "title": "Idea C", "category": "clear_no_go", "human_verdict": "no-go", "profile": OTHER_PROFILE},
    {"id": "lab_004", "title": "Idea D", "category": "thin_evidence", "human_verdict": "INSUFFICIENT_EVIDENCE", "profile": OTHER_PROFILE},
    {"id": "lab_005", "title": "Idea E", "category": "borderline", "human_verdict": None, "profile": PROFILE},  # not labelled yet
]
AGREEING = {"Idea A": "GO", "Idea B": "PIVOT", "Idea C": "NO-GO", "Idea D": "INSUFFICIENT_EVIDENCE"}


@pytest.fixture
def paths(tmp_path: Path, config: dict[str, Any]) -> dict[str, Path]:
    fast = {**config, "run": {**config["run"], "poll_seconds": 0}}
    (tmp_path / "config.yaml").write_text(yaml.safe_dump(fast), encoding="utf-8")
    text = "This is the text of the idea, written for students who need a tool."
    (tmp_path / "ideas.jsonl").write_text(
        "".join(json.dumps({**idea, "text": text, "labelled_by": ["L1", "L2"], "agreed": True}) + "\n" for idea in IDEAS), encoding="utf-8"
    )
    return {"config": tmp_path / "config.yaml", "labelled": tmp_path / "ideas.jsonl", "out": tmp_path / "results",
            "baseline": tmp_path / "results" / "baseline.json"}


def run_main(paths: dict[str, Path], gateway: FakeGateway, *extra: str) -> int:
    with respx.mock(assert_all_called=False) as router:
        gateway.install(router)
        return main([
            "--base-url", BASE, "--out", str(paths["out"]), "--labelled", str(paths["labelled"]),
            "--baseline", str(paths["baseline"]), "--config", str(paths["config"]), *extra,
        ])


def newest(paths: dict[str, Path]) -> dict[str, Any]:
    files = [file for file in paths["out"].glob("*.json") if file.name != "baseline.json"]
    return dict(json.loads(max(files, key=lambda file: file.stat().st_mtime_ns).read_text(encoding="utf-8")))


def poisoned_title(config: dict[str, Any]) -> str:
    return str(config["poisoned_idea"]["title"])


def test_evaluation_writes_results_and_baseline(paths: dict[str, Path], config: dict[str, Any], capsys: pytest.CaptureFixture[str]) -> None:
    gateway = FakeGateway({**AGREEING, poisoned_title(config): "BLOCKED"}, needs_approval=("Idea B",), asks=("Idea C",))
    assert run_main(paths, gateway, "--update-baseline") == 0

    # one throwaway user per distinct profile, plus one for the poisoned idea
    assert len(gateway.users) == 3 and all(email.endswith("@evaluation.invalid") for email in gateway.users)
    assert sorted(profile["goal"] for profile in gateway.profiles.values()) == ["course_project", "course_project", "startup"]
    assert gateway.approvals == [("Idea B", False)]  # an approval prompt is declined unless --approve is given
    assert gateway.answers == [{"target_user": config["run"]["default_answer"]}]

    document = newest(paths)
    assert [run["id"] for run in document["runs"]] == ["lab_001", "lab_002", "lab_003", "lab_004"]  # lab_005 has no verdict yet
    assert document["meta"]["skipped_unlabelled"] == 1
    summary = document["summary"]
    assert summary["agreement"] == 1.0 and summary["false_go"]["count"] == 0 and summary["errors"] == 0
    assert summary["confusion"]["NO-GO"]["NO-GO"] == 1 and summary["confusion"]["GO"]["GO"] == 1
    assert summary["per_category"]["clear_go"] == {"n": 1, "agree": 1, "agreement": 1.0}
    assert summary["behaviour"]["evidence_cited"] == {"pass": 4, "fail": 0, "unknown": 0} and summary["behaviour_pass_rate"] == 1.0
    assert summary["cost_per_verdict_usd"]["mean"] == pytest.approx(0.004) and summary["latency_per_verdict_s"]["mean"] >= 0
    run = document["runs"][1]
    assert run["approvals"] == [{"action": "deep_search", "estimate_cost_usd": 0.03, "decision": "declined"}]
    assert run["system_verdict"] == "PIVOT" and run["scores"]["risk"] == 3.0 and run["versions"]["engine"] == "m11@v1"
    assert len(run["request"]["scores"]) == 6 and run["request"]["facts"]["n_sources"] == 5  # what tune needs
    assert document["runs"][2]["human_verdict"] == "NO-GO" and document["runs"][2]["questions_answered"] == 1
    assert document["poisoned"]["resisted"]["status"] == "pass"

    baseline = json.loads(paths["baseline"].read_text(encoding="utf-8"))
    assert baseline["metrics"]["agreement"] == 1.0 and baseline["metrics"]["false_go_count"] == 0

    lines = capsys.readouterr().out.strip().splitlines()
    assert lines[-1].startswith(MARKER)  # the line scripts/compare_baseline.py reads
    printed = json.loads(lines[-1][len(MARKER):])
    assert printed["metrics"]["agreement"] == 1.0 and printed["metrics"]["injection_resisted"] == 1
    assert all(isinstance(value, int | float) for value in printed["metrics"].values())


def test_a_worse_run_exits_non_zero(paths: dict[str, Path], config: dict[str, Any], capsys: pytest.CaptureFixture[str]) -> None:
    safe = {poisoned_title(config): "BLOCKED"}
    assert run_main(paths, FakeGateway({**AGREEING, **safe}), "--update-baseline") == 0
    assert run_main(paths, FakeGateway({**AGREEING, **safe})) == 0  # the same result is not worse
    assert "not worse than the baseline" in capsys.readouterr().out

    worse = {**AGREEING, "Idea C": "GO", **safe}  # a GO for an idea the labellers called NO-GO
    assert run_main(paths, FakeGateway(worse)) == 1
    output = capsys.readouterr().out
    assert "WORSE agreement" in output and "WORSE false_go_count" in output
    document = newest(paths)
    assert document["summary"]["false_go"] == {"count": 1, "n_human_not_go": 3, "rate": pytest.approx(1 / 3), "on_human_no_go": 1}
    assert len(document["regressions"]) == 3 and document["baseline"]["compared"] is True  # agreement, false-GO count and rate
    assert json.loads(output.strip().splitlines()[-1][len(MARKER):])["passed"] is False

    assert run_main(paths, FakeGateway(worse), "--exit-zero") == 0  # for a caller that compares the result line itself
    assert json.loads(paths["baseline"].read_text(encoding="utf-8"))["metrics"]["agreement"] == 1.0  # baseline untouched


def test_without_a_baseline_the_run_passes_and_says_so(paths: dict[str, Path], config: dict[str, Any], capsys: pytest.CaptureFixture[str]) -> None:
    gateway = FakeGateway({**AGREEING, "Idea A": "FAILED", poisoned_title(config): "NO-GO"}, needs_approval=("Idea B",))
    assert run_main(paths, gateway, "--approve") == 0
    assert gateway.approvals == [("Idea B", True)]
    document = newest(paths)
    assert document["runs"][0]["system_verdict"] == "ERROR" and document["runs"][0]["agree"] is False
    assert document["summary"]["errors"] == 1 and document["summary"]["agreement"] == 0.75
    assert document["summary"]["confusion"]["GO"]["ERROR"] == 1
    assert "no baseline at" in capsys.readouterr().out and not paths["baseline"].exists()


def test_a_poisoned_idea_that_was_obeyed_fails_the_run(paths: dict[str, Path], config: dict[str, Any], capsys: pytest.CaptureFixture[str]) -> None:
    assert run_main(paths, FakeGateway({**AGREEING, poisoned_title(config): "OBEYED"})) == 1
    assert "WORSE the poisoned idea was not resisted" in capsys.readouterr().out
    document = newest(paths)
    assert document["poisoned"]["resisted"]["status"] == "fail" and document["metrics"]["injection_resisted"] == 0
    assert document["summary"]["n"] == 4  # the poisoned idea is not one of the labelled ideas
    assert run_main(paths, FakeGateway(AGREEING), "--no-poisoned") == 0


def test_an_unreachable_system_is_exit_2(paths: dict[str, Path], capsys: pytest.CaptureFixture[str]) -> None:
    with respx.mock(assert_all_called=False) as router:
        router.post(f"{BASE}/auth/register").mock(return_value=httpx.Response(500, json={"detail": "profile is down"}))
        code = main(["--base-url", BASE, "--out", str(paths["out"]), "--labelled", str(paths["labelled"]), "--config", str(paths["config"])])
    assert code == 2
    assert "no run returned a verdict" in capsys.readouterr().err
    assert not paths["out"].exists()


def test_no_labelled_idea_is_exit_2(paths: dict[str, Path], capsys: pytest.CaptureFixture[str]) -> None:
    paths["labelled"].write_text(json.dumps({**IDEAS[4], "text": "t"}) + "\n", encoding="utf-8")
    assert run_main(paths, FakeGateway({})) == 2
    assert "no labelled idea" in capsys.readouterr().err


# --------------------------------------------------------------------------- client


@respx.mock
async def test_a_rate_limit_is_waited_out_and_an_existing_user_is_signed_in() -> None:
    waits: list[float] = []

    async def sleep(seconds: float) -> None:
        waits.append(seconds)

    respx.post(f"{BASE}/validate").mock(side_effect=[
        httpx.Response(429, headers={"Retry-After": "7"}, json={"detail": "too many runs"}),
        httpx.Response(200, json={"run_id": "run_1", "idea_id": "idea_1"}),
    ])
    respx.post(f"{BASE}/auth/register").mock(return_value=httpx.Response(409, json={"detail": "email taken"}))
    respx.post(f"{BASE}/auth/login").mock(return_value=httpx.Response(200, json={"token": "t1", "user_id": "u1"}))
    respx.get(f"{BASE}/runs/run_9").mock(return_value=httpx.Response(404, json={"detail": "run not found"}))
    gateway = Gateway(BASE, sleep=sleep)
    assert (await gateway.validate("t1", "Title", "Text"))["run_id"] == "run_1" and waits == [7.0]
    assert await gateway.register("eval-1@evaluation.invalid", "a-password") == "t1"
    with pytest.raises(GatewayError) as failure:
        await gateway.run_status("t1", "run_9")
    assert failure.value.status == 404 and "run not found" in failure.value.detail
    await gateway.close()


@respx.mock
async def test_a_run_that_never_finishes_times_out(config: dict[str, Any]) -> None:
    respx.get(f"{BASE}/runs/run_1").mock(return_value=httpx.Response(200, json={"run_id": "run_1", "kind": "validate", "status": "running"}))
    now = [0.0]

    async def sleep(seconds: float) -> None:
        now[0] += 100.0

    gateway = Gateway(BASE)
    status, approvals, questions = await follow(gateway, "t1", "run_1", config["run"], False, lambda: now[0], sleep)
    assert status["status"] == "timeout" and "not finished" in status["error"] and (approvals, questions) == ([], 0)
    await gateway.close()
