import json

import pytest
from fastapi.testclient import TestClient

from eval.demo_api import app

client = TestClient(app)


@pytest.mark.parametrize(("code", "expected"), [("S1", 0), ("S2", 9), ("S3", 5)])
def test_demo_stream(code: str, expected: int) -> None:
    cases = {c["id"]: c for c in client.get("/api/cases").json()}
    docs = {d["id"]: d["text"] for d in cases[code]["docs"]}
    response = client.post("/api/checks/" + code)
    assert response.headers["content-type"].startswith("text/event-stream")
    events = [json.loads(s.removeprefix("data: ")) for s in response.text.strip().split("\n\n")]
    assert list(dict.fromkeys(x["stage"] for x in events[:-1])) == [
        "read",
        "extract",
        "resolve",
        "graph",
        "validate",
        "assess",
        "explain",
        "report",
    ]
    result = events[-1]["result"]
    assert result["scenario_id"] == code
    assert len(result["findings"]) == expected
    assert result["checklist"] and result["facts"]
    assert set(result["answers"]) == {f["id"] for f in result["findings"]}
    assert all(answer["status"] == "ok" for answer in result["answers"].values())
    if code == "S2":
        answer = result["answers"]["fnd:X-UNCONFIRMED-logs-ad-02"]
        assert any("ci:logs-ad-02" in claim["cites"] for claim in answer["claims"])
    for fact in result["facts"]:
        assert fact["quote"] and " ".join(fact["quote"].split()) in " ".join(
            docs[fact["doc"]].split()
        )


def test_demo_rejects_unknown_scenario() -> None:
    assert client.post("/api/checks/S9").status_code == 422
