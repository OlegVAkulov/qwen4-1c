import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from zipfile import ZipFile

from tools.audit_adapter import inspect


class AdapterTest(unittest.TestCase):
    def make(self, layout="rank_major"):
        names = ["gate_up_proj", "down_proj"]
        fused = dict(lora_A_layout="grouped_by_expert", parameters={
            n: dict(num_experts=256, lora_B_layout=layout) for n in names})
        cfg = dict(peft_type="LORA", r=16, lora_alpha=32,
                   target_parameters=["mlp.experts." + n for n in names],
                   target_modules="hyper_connection|ple",
                   auto_mapping=dict(base_model_class="Qwen4MoeForCausalLM",
                                     unsloth_fused_expert_lora=fused))
        header = json.dumps({"a": dict(dtype="U8", shape=[1], data_offsets=[0, 1])}).encode()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "test.zip"
        with ZipFile(path, "w") as archive:
            archive.writestr("adapter_config.json", json.dumps(cfg))
            archive.writestr("adapter_model.safetensors",
                             len(header).to_bytes(8, "little") + header + b"x")
        meta = dict(bytes=path.stat().st_size, sha256=hashlib.sha256(path.read_bytes()).hexdigest())
        return path, dict(source="test", revision="fixture", training=dict(adapter=meta))

    def test_unverified_base(self):
        result = inspect(*self.make())
        self.assertFalse(result["base_compatibility_verified"])
        self.assertIsNone(result["base_revision_in_adapter"])
        self.assertEqual(result["tensor_count"], 1)

    def test_layout(self):
        with self.assertRaises(ValueError):
            inspect(*self.make("unknown"))

    def test_hash(self):
        path, manifest = self.make()
        manifest["training"]["adapter"]["sha256"] = "0" * 64
        with self.assertRaises(ValueError):
            inspect(path, manifest)
