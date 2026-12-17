"""English toxicity inference; no Discord actions or raw message logging."""
from contextlib import asynccontextmanager
from hashlib import sha256
import json
import logging
import os
from pathlib import Path
from time import perf_counter
from typing import Annotated

from fastapi import FastAPI, Request
import numpy as np
import onnxruntime as ort
from pydantic import BaseModel, ConfigDict, Field
from tokenizers import Tokenizer

ROOT = Path(__file__).resolve().parents[1]
Text = Annotated[str, Field(min_length=1, max_length=4000, strict=True)]
logger = logging.getLogger("uvicorn.error")


class PredictRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    texts: Annotated[list[Text], Field(min_length=1, max_length=8)]


class Prediction(BaseModel):
    scores: dict[str, float]
    truncated: bool


class PredictResponse(BaseModel):
    model: str
    revision: str
    model_sha256: str
    model_ms: float
    processing_ms: float
    predictions: list[Prediction]


def digest(path: Path):
    result = sha256()
    with path.open("rb") as stream:
        while block := stream.read(1024 * 1024):
            result.update(block)
    return result.hexdigest()


class ToxicityModel:
    def __init__(self, folder: Path):
        self.manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
        if set(self.manifest["sha256"]) != {"model.onnx", "tokenizer.json", "config.json"}:
            raise ValueError("Incomplete artifact manifest")
        for filename, expected in self.manifest["sha256"].items():
            if digest(folder / filename) != expected:
                raise ValueError(f"Artifact hash mismatch: {filename}")
        self.model_sha256 = self.manifest["sha256"]["model.onnx"]
        self.tokenizer = Tokenizer.from_file(str(folder / "tokenizer.json"))
        self.tokenizer.enable_truncation(max_length=128)
        self.tokenizer.enable_padding(pad_id=0, pad_token="[PAD]")
        config = json.loads((folder / "config.json").read_text(encoding="utf-8"))
        self.labels = [config["id2label"][str(index)] for index in range(len(config["id2label"]))]
        options = ort.SessionOptions()
        threads = int(os.environ.get("ORT_THREADS", "1"))
        if threads < 1:
            raise ValueError("ORT_THREADS must be at least 1")
        options.intra_op_num_threads = threads
        options.inter_op_num_threads = 1
        self.session = ort.InferenceSession(str(folder / "model.onnx"), sess_options=options, providers=["CPUExecutionProvider"])
        self.classify(["Warm up."])

    def classify(self, texts: list[str]):
        started = perf_counter()
        encoded = self.tokenizer.encode_batch(texts)
        arrays = {
            "input_ids": np.asarray([item.ids for item in encoded], dtype=np.int64),
            "attention_mask": np.asarray([item.attention_mask for item in encoded], dtype=np.int64),
            "token_type_ids": np.asarray([item.type_ids for item in encoded], dtype=np.int64),
        }
        feeds = {item.name: arrays[item.name] for item in self.session.get_inputs()}
        model_start = perf_counter()
        logits = self.session.run(None, feeds)[0]
        model_ms = (perf_counter() - model_start) * 1000
        if logits.shape != (len(texts), len(self.labels)) or not np.isfinite(logits).all():
            raise RuntimeError("Invalid model output")
        scores = 1 / (1 + np.exp(-np.clip(logits, -80, 80)))
        return PredictResponse(
            model=self.manifest["base_model"], revision=self.manifest["revision"],
            model_sha256=self.model_sha256, model_ms=model_ms,
            processing_ms=(perf_counter() - started) * 1000,
            predictions=[Prediction(scores=dict(zip(self.labels, map(float, row), strict=True)), truncated=bool(item.overflowing)) for row, item in zip(scores, encoded, strict=True)],
        )


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.model = ToxicityModel(Path(os.environ.get("MODEL_DIR", str(ROOT / "models" / "toxic-bert"))))
    logger.info("ONNX ready model=%s sha256=%s", app.state.model.manifest["base_model"], app.state.model.model_sha256)
    try:
        yield
    finally:
        del app.state.model


app = FastAPI(title="Discord English Toxicity API", version="0.2.0", lifespan=lifespan)


@app.get("/health")
@app.get("/ping", include_in_schema=False)
def health(request: Request):
    model = request.app.state.model
    return {"status": "ready", "model": model.manifest["base_model"], "revision": model.manifest["revision"], "model_sha256": model.model_sha256, "provider": "CPUExecutionProvider", "max_tokens": 128}


@app.post("/predict", response_model=PredictResponse)
@app.post("/invocations", response_model=PredictResponse, include_in_schema=False)
def predict(body: PredictRequest, request: Request):
    return request.app.state.model.classify(body.texts)
