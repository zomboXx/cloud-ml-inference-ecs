"""Download a pinned FP32 ONNX conversion, verify its upstream hash and record provenance."""
from datetime import datetime, timezone
from hashlib import sha1, sha256
import json
from pathlib import Path
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
REPOSITORY = "Xenova/toxic-bert"
REVISION = "65cbc2607cb7fad64f98d1e8a5a3d1f8577895fd"
FILES = {"onnx/model.onnx": "model.onnx", "tokenizer.json": "tokenizer.json", "config.json": "config.json"}


def main():
    folder = ROOT / "models" / "toxic-bert"
    folder.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(f"https://huggingface.co/api/models/{REPOSITORY}/revision/{REVISION}?blobs=true", timeout=30) as response:
        metadata = json.load(response)
    siblings = {entry["rfilename"]: entry for entry in metadata["siblings"]}
    hashes = {}
    for remote, local in FILES.items():
        info = siblings[remote]
        expected_sha256 = info.get("lfs", {}).get("sha256")
        target = folder / local
        if target.exists() and expected_sha256 and sha256(target.read_bytes()).hexdigest() == expected_sha256:
            print(f"Verified existing {local}", flush=True)
        else:
            temporary = target.with_suffix(target.suffix + ".part")
            with urllib.request.urlopen(f"https://huggingface.co/{REPOSITORY}/resolve/{REVISION}/{remote}", timeout=120) as response, temporary.open("wb") as stream:
                total = 0
                progress = 0
                while block := response.read(1024 * 1024):
                    stream.write(block)
                    total += len(block)
                    if total - progress >= 32 * 1024 * 1024:
                        print(f"{local}: {total // (1024 * 1024)} MiB", flush=True)
                        progress = total
            payload = temporary.read_bytes()
            if len(payload) != info["size"]:
                raise ValueError(f"Unexpected size for {local}")
            if expected_sha256:
                if sha256(payload).hexdigest() != expected_sha256:
                    raise ValueError(f"SHA-256 mismatch for {local}")
            elif sha1(f"blob {len(payload)}\0".encode() + payload).hexdigest() != info["blobId"]:
                raise ValueError(f"Git blob hash mismatch for {local}")
            temporary.replace(target)
        hashes[local] = sha256(target.read_bytes()).hexdigest()
    manifest = {
        "base_model": "unitary/toxic-bert", "conversion_repository": REPOSITORY,
        "revision": REVISION, "precision": "FP32", "base_model_license": "Apache-2.0",
        "downloaded_at_utc": datetime.now(timezone.utc).isoformat(), "sha256": hashes,
        "note": "Pre-exported ONNX artifact by Xenova; this project does not claim to have trained or exported these weights.",
    }
    (folder / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(manifest, indent=2), flush=True)


if __name__ == "__main__":
    main()
