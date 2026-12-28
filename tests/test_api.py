import pytest
from fastapi.testclient import TestClient

from qrc.api import create_app
from qrc.data import canonical_csv


@pytest.fixture
def client(sqlite_db):
    return TestClient(create_app())


def test_full_flow(client, sample_df):
    csv = canonical_csv(sample_df.iloc[:-1])
    r = client.post("/datasets?name=demo", content=csv, headers={"content-type": "text/csv"})
    assert r.status_code == 201, r.text
    ds = r.json()
    assert client.post("/datasets?name=again", content=csv).status_code == 200

    body = {"dataset_id": ds["id"], "model": "logreg"}
    r = client.post("/experiments", json=body)
    assert r.status_code == 202 and r.json()["created"]
    exp_id = r.json()["id"]
    r2 = client.post("/experiments", json=body)
    assert r2.status_code == 200 and r2.json()["id"] == exp_id

    exp = client.get(f"/experiments/{exp_id}").json()
    assert exp["status"] == "succeeded" and exp["report"]["schema"] == "qrc.report.v1"

    a = client.post(f"/experiments/{exp_id}/ask", json={"question": "Did it beat buy and hold?"})
    assert a.status_code == 200 and a.json()["grounding"]["grounded"]
    adv = client.post(f"/experiments/{exp_id}/ask", json={"question": "Should I buy now?"})
    assert adv.json()["refused"]

    p = client.post(f"/experiments/{exp_id}/paper/step", content=canonical_csv(sample_df))
    assert p.status_code == 200 and p.json()["created"]
    assert len(client.get(f"/experiments/{exp_id}/paper").json()["trades"]) == 1

    m = client.get("/metrics").text
    assert 'qrc_experiments{status="succeeded"} 1' in m and "qrc_http_requests_total" in m
    assert client.get("/health").json()["db"] == "ok"
    assert len(client.get("/experiments").json()) == 1


def test_errors(client, sample_df):
    bad = canonical_csv(sample_df.head(50))
    r = client.post("/datasets?name=x", content=bad)
    assert r.status_code == 422 and r.json()["detail"]["errors"]
    assert client.post("/experiments", json={"dataset_id": "nope"}).status_code == 404
    assert client.post("/experiments", json={"dataset_id": "x", "model": "gpt"}).status_code == 422
    assert client.get("/experiments/nope").status_code == 404
    assert client.post("/experiments/nope/ask", json={"question": "hello"}).status_code == 404
