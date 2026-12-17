from fastapi.testclient import TestClient
import pytest
from app.main import app


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as api:
        yield api


def test_real_model_scores_and_health(client):
    response = client.post("/predict", json={"texts": ["Thank you for your help.", "You are a stupid idiot."]})
    assert response.status_code == 200
    body = response.json()
    assert body["model"] == "unitary/toxic-bert"
    good, rude = body["predictions"]
    assert good["scores"]["toxic"] < rude["scores"]["toxic"]
    for prediction in body["predictions"]:
        assert set(prediction["scores"]) == {"toxic", "severe_toxic", "obscene", "threat", "insult", "identity_hate"}
        assert all(0 <= value <= 1 for value in prediction["scores"].values())
        assert prediction["truncated"] is False
    assert client.get("/health").json()["model_sha256"] == body["model_sha256"]


@pytest.mark.parametrize("body", [{"texts": []}, {"texts": [""]}, {"texts": ["x" * 4001]}, {"texts": ["ok"] * 9}, {"texts": [123]}, {"texts": ["ok"], "unexpected": True}])
def test_invalid_input(client, body):
    assert client.post("/predict", json=body).status_code == 422


def test_truncation_is_explicit(client):
    response = client.post("/predict", json={"texts": ["hello " * 200]})
    assert response.status_code == 200
    assert response.json()["predictions"][0]["truncated"] is True


def test_batch_and_single_are_equivalent(client):
    text = "Thanks for the useful answer."
    single = client.post("/predict", json={"texts": [text]}).json()["predictions"][0]["scores"]
    batch = client.post("/predict", json={"texts": [text, "A longer sentence for testing dynamic padding."]}).json()["predictions"][0]["scores"]
    assert batch == pytest.approx(single, abs=1e-5)


def test_sagemaker_route_aliases(client):
    assert client.get("/ping").status_code == 200
    assert client.post("/invocations", json={"texts": ["Hello."]}).status_code == 200


def test_missing_artifact_fails_startup(monkeypatch, tmp_path):
    monkeypatch.setenv("MODEL_DIR", str(tmp_path))
    with pytest.raises(FileNotFoundError):
        with TestClient(app):
            pass
