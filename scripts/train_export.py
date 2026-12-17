"""Train a small image classifier and verify exported ONNX on a held-out split."""

from hashlib import sha256
import json
from pathlib import Path

import numpy as np
import onnxruntime as ort
from sklearn.datasets import load_digits
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score
from sklearn.model_selection import train_test_split
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from skl2onnx import convert_sklearn
from skl2onnx.common.data_types import FloatTensorType

ROOT = Path(__file__).resolve().parents[1]


def main():
    dataset = load_digits()
    x_train, x_test, y_train, y_test = train_test_split(
        dataset.data.astype(np.float32), dataset.target,
        test_size=0.2, random_state=42, stratify=dataset.target,
    )
    pipeline = make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000, random_state=42))
    pipeline.fit(x_train, y_train)
    model = convert_sklearn(
        pipeline, initial_types=[("pixels", FloatTensorType([None, 64]))],
        target_opset=17, options={id(pipeline[-1]): {"zipmap": False}},
    )
    artifact = model.SerializeToString()
    session = ort.InferenceSession(artifact, providers=["CPUExecutionProvider"])
    labels, probabilities = session.run(None, {"pixels": x_test})
    np.testing.assert_array_equal(labels, pipeline.predict(x_test))
    np.testing.assert_allclose(probabilities, pipeline.predict_proba(x_test), atol=1e-5)
    metadata = {
        "dataset": "sklearn.datasets.load_digits (UCI Optical Recognition of Handwritten Digits)",
        "source": "https://scikit-learn.org/stable/modules/generated/sklearn.datasets.load_digits.html",
        "seed": 42, "train_samples": len(y_train), "test_samples": len(y_test),
        "test_accuracy": float(accuracy_score(y_test, labels)),
        "onnx_sklearn_label_agreement": True,
        "sha256": sha256(artifact).hexdigest(),
        "input": "float32 [batch,64]; row-major 8x8 grayscale pixels in [0,16]",
        "classes": list(range(10)),
    }
    (ROOT / "models").mkdir(exist_ok=True)
    (ROOT / "models" / "digits.onnx").write_bytes(artifact)
    (ROOT / "models" / "metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    sample = {"instances": [x_test[0].tolist()]}
    checked_in_sample = ROOT / "examples" / "request.json"
    checked_in_sample.parent.mkdir(exist_ok=True)
    checked_in_sample.write_text(json.dumps(sample, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({**metadata, "example_expected_label": int(y_test[0])}, indent=2))


if __name__ == "__main__":
    main()
