"""Structural checks only. No tensor execution, model code or network access."""
import argparse
import hashlib
import json
from pathlib import Path
import zipfile

from audit_adapter import inspect


def require(condition, description):
    if not condition:
        raise ValueError(description)


def header(stream):
    size = int.from_bytes(stream.read(8), "little")
    require(2 <= size <= 32 << 20, "invalid header size")
    raw = stream.read(size)
    require(len(raw) == size, "incomplete header")
    return raw


def match(weights, base):
    dense = fused = 0
    pairs = {k.split(".lora_A.")[0] for k in weights if k.endswith(".lora_A.weight")}
    require(len(pairs) * 2 == len(weights), "unpaired tensors")
    for name in sorted(pairs):
        a = weights[name + ".lora_A.weight"]["shape"]
        b = weights[name + ".lora_B.weight"]["shape"]
        prefix = "base_model.model.model."
        require(name.startswith(prefix), name)
        target = "model.language_model." + name[len(prefix):]
        if ".mlp.experts" in target:
            path = target.split(".experts")[0] + ".experts."
            if target == path + "base_layer":
                roles = ["gate_proj", "up_proj"]
            else:
                require(target == path.rstrip("."), target)
                roles = ["down_proj"]
            require(a[0] == b[1] == 256 * 16, target)
            for i in range(256):
                shapes = [base[path + str(i) + "." + role + ".weight"] for role in roles]
                require(all(shape[1] == a[1] for shape in shapes)
                        and sum(shape[0] for shape in shapes) == b[0], target)
            fused += 1
        else:
            require(a[0] == b[1] == 16 and base[target + ".weight"] == [b[0], a[1]], target)
            dense += 1
    return dense, fused


def verify(archive, directory, manifest):
    result = inspect(archive, manifest)
    with zipfile.ZipFile(archive) as z:
        with z.open("adapter/adapter_model.safetensors") as stream:
            weights = json.loads(header(stream))
            weights.pop("__metadata__", None)
        table, = json.loads(z.read("adapter/frozen_tables.json"))["tables"].values()
    base = {}
    for i in range(1, 34):
        name = f"model-{i:05d}-of-00033.safetensors"
        path = directory / name
        if path.is_file():
            with path.open("rb") as f:
                raw = header(f)
        else:
            raw = (directory / (name + ".json")).read_bytes()
        if name in table["files"]:
            require(hashlib.sha256(raw).hexdigest() == table["files"][name]["header_sha256"], name)
        tensors = json.loads(raw)
        tensors.pop("__metadata__", None)
        require(not base.keys() & tensors.keys(), name)
        base.update({k: v["shape"] for k, v in tensors.items()})
    require(len(table["files"]) == 11, "unexpected PLE manifest")
    for row in table["tensors"]:
        require(base[row["name"]] == row["shape"], row["name"])
    dense, fused = match(weights, base)
    require((dense, fused) == (554, 80), "unexpected coverage")
    return dict(result, dense_pairs=dense, fused_pairs=fused,
                ple_shapes=len(table["tensors"]), matched_header_hashes=11)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    path = Path(__file__).resolve().parents[1] / "docs/source-manifest.json"
    print(json.dumps(verify(args.archive, args.directory, json.loads(path.read_text("utf8"))), indent=2))
