"""Inspect the pinned upstream LoRA without extracting or loading model code."""
import argparse
import hashlib
import json
from pathlib import Path
import zipfile


def check_config(config):
    if (config["peft_type"], config["r"], config["lora_alpha"]) != ("LORA", 16, 32):
        raise ValueError("unexpected adapter")
    auto = config["auto_mapping"]
    fused = auto["unsloth_fused_expert_lora"]
    if auto["base_model_class"] != "Qwen4MoeForCausalLM":
        raise ValueError("unexpected model class")
    if fused["lora_A_layout"] != "grouped_by_expert":
        raise ValueError("unexpected A layout")
    for name in ("gate_up_proj", "down_proj"):
        proj = fused["parameters"][name]
        if ("mlp.experts." + name not in config["target_parameters"]
                or proj["num_experts"] != 256 or proj["lora_B_layout"] != "rank_major"):
            raise ValueError(name)
    for target in ("hyper_connection", "ple"):
        if target not in config["target_modules"]:
            raise ValueError(target)


def inspect(path, manifest):
    expected = manifest["training"]["adapter"]
    with path.open("rb") as stream:
        if (path.stat().st_size != expected["bytes"]
                or hashlib.file_digest(stream, "sha256").hexdigest() != expected["sha256"]):
            raise ValueError("adapter ZIP checksum or length mismatch")
        with zipfile.ZipFile(stream) as archive:
            config_file, = [p for p in archive.infolist()
                            if p.filename.endswith("adapter_config.json")]
            if config_file.file_size > 100_000:
                raise ValueError("oversized config")
            config = json.loads(archive.read(config_file))
            check_config(config)
            weights, = [p for p in archive.infolist()
                        if p.filename.endswith("adapter_model.safetensors")]
            with archive.open(weights) as data:
                length = int.from_bytes(data.read(8), "little")
                if not 2 <= length <= 32 << 20:
                    raise ValueError("invalid safetensors header size")
                tensors = json.loads(data.read(length))
                tensors.pop("__metadata__", None)
                if not tensors or max(t["data_offsets"][1] for t in tensors.values()) != weights.file_size - length - 8:
                    raise ValueError("invalid weights size")
    return {"source": manifest["source"], "revision": manifest["revision"],
            "adapter_sha256": expected["sha256"], "tensor_count": len(tensors),
            "base_revision_in_adapter": config.get("revision"),
            "base_compatibility_verified": False, "training_performed": False}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    manifest_path = Path(__file__).resolve().parents[1] / "docs/source-manifest.json"
    print(json.dumps(inspect(parser.parse_args().archive, json.loads(
        manifest_path.read_text("utf8"))), indent=2))
