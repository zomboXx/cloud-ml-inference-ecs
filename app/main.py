"""Load one ONNX session per process; serve bounded CPU inference batches."""

from contextlib import asynccontextmanager
from hashlib import sha256
import logging
import os
from pathlib import Path
from time import perf_counter
from typing import Annotated

from fastapi import FastAPI, Request
import numpy as np
import onnxruntime as ort
from pydantic import BaseModel, ConfigDict, Field

ROOT = Path(__file__).resolve().parents[1]
Pixel = Annotated[float, Field(ge=0, le=16, allow_inf_nan=False)]
Image = Annotated[list[Pixel], Field(min_length=64, max_length=64)]
logger = logging.getLogger("uvicorn.error")


class PredictRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    instances: Annotated[list[Image], Field(min_length=1, max_length=64)]


class Prediction(BaseModel):
    label: int
    probabilities: list[float]


class PredictResponse(BaseModel):
    model_sha256: str
    inference_ms: float
    predictions: list[Prediction]


@asynccontextmanager
async def lifespan(app: FastAPI):
    path = Path(os.environ.get("MODEL_PATH", ROOT / "models" / "digits.onnx"))
    # Fail startup if the artifact is absent, instead of serving unhealthy tasks.
    digest = sha256(path.read_bytes()).hexdigest()
    options = ort.SessionOptions()
    options.intra_op_num_threads = int(os.environ.get("ORT_THREADS", "1"))
    if options.intra_op_num_threads < 1:
        raise ValueError("ORT_THREADS must be at least 1")
    options.inter_op_num_threads = 1
    session = ort.InferenceSession(
        str(path), sess_options=options, providers=["CPUExecutionProvider"]
    )
    session.run(None, {session.get_inputs()[0].name: np.zeros((1, 64), dtype=np.float32)})
    app.state.session = session
    app.state.model_sha256 = digest
    logger.info("Model ready sha256=%s provider=CPUExecutionProvider", digest)
    try:
        yield
    finally:
        del app.state.session


app = FastAPI(title="Digits ONNX Inference", version="0.1.0", lifespan=lifespan)


@app.get("/health")
def health(request: Request):
    return {"status": "ready", "model_sha256": request.app.state.model_sha256}


@app.post("/predict", response_model=PredictResponse)
def predict(body: PredictRequest, request: Request):
    session = request.app.state.session
    values = np.asarray(body.instances, dtype=np.float32)
    started = perf_counter()
    labels, probabilities = session.run(None, {session.get_inputs()[0].name: values})
    elapsed_ms = (perf_counter() - started) * 1000
    return PredictResponse(
        model_sha256=request.app.state.model_sha256,
        inference_ms=elapsed_ms,
        predictions=[
            Prediction(label=int(label), probabilities=probs.tolist())
            for label, probs in zip(labels, probabilities, strict=True)
        ],
    )
