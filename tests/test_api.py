import json
from pathlib import Path

from fastapi.testclient import TestClient
import pytest

from app.main import app

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def client():
    with TestClient(app) as api:
        yield api


def test_actual_onnx_prediction_and_health(client):
    sample = json.loads((ROOT / "examples" / "request.json").read_text())
    response = client.post("/predict", json=sample)
    assert response.status_code == 200
    body = response.json()
    prediction = body["predictions"][0]
    assert prediction["label"] == 5
    assert len(prediction["probabilities"]) == 10
    assert sum(prediction["probabilities"]) == pytest.approx(1, abs=1e-5)
    assert body["inference_ms"] >= 0
    assert client.get("/health").json() == {"status": "ready", "model_sha256": body["model_sha256"]}


@pytest.mark.parametrize("instances", [[], [[0] * 63], [[0] * 65], [[17] * 64], [[-1] * 64], [[0] * 64] * 65])
def test_reject_invalid_images(client, instances):
    assert client.post("/predict", json={"instances": instances}).status_code == 422


def test_batch_matches_single_inference(client):
    sample = json.loads((ROOT / "examples" / "request.json").read_text())
    single = client.post("/predict", json=sample).json()["predictions"][0]
    batch = client.post("/predict", json={"instances": sample["instances"] * 3}).json()
    for prediction in batch["predictions"]:
        assert prediction["label"] == single["label"]
        assert prediction["probabilities"] == pytest.approx(single["probabilities"], abs=1e-5)


def test_missing_model_fails_startup(monkeypatch, tmp_path):
    monkeypatch.setenv("MODEL_PATH", str(tmp_path / "absent.onnx"))
    with pytest.raises(FileNotFoundError):
        with TestClient(app):
            pass
