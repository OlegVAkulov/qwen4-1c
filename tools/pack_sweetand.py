"""Repack an already normalized pair of sweetand GGUFs, using Basalt's own quantizer."""

from pathlib import Path
import argparse
import hashlib, json
import sys
import numpy as np


def install(converter, batch):
    import checkpoint_experts as ck

    S = converter.S

    class ExpertPack(S.Experts):
        def __init__(self, model, layers=None):
            super().__init__(model, layers)
            if self.layers != list(range(40)) or self.n_expert != 256:
                raise ValueError("expected 40 x 256 routed experts")
            self.blob = (
                1024 * S.nvfp4_row_bytes(2048)
                + 2048 * S.nvfp4_row_bytes(512)
                + S.NVFP4_TAIL
            )
            self.total = self.blob * self.n_expert * self.n_layers
            for layer, _, _, _, _, names, _ in self.layout:
                for role, name in zip(("gate", "up", "down"), names, strict=True):
                    t = self.model.where[name][1]
                    shape = [512, 2048, 256] if role == "down" else [2048, 512, 256]
                    if (
                        name != f"blk.{layer}.ffn_{role}_exps.weight"
                        or list(t.shape) != shape
                        or t.type_name not in {"Q4_K", "Q6_K"}
                    ):
                        raise ValueError(f"unexpected tensor {t}")

        def layout_text(self):
            return S.nvfp4_layout_text(
                self.n_expert,
                self.total,
                [
                    (i, S.NVFP4, S.NVFP4, i * self.n_expert * self.blob, self.blob)
                    for i in self.layers
                ],
            )

        def chunks(self):
            import nvfp4_gptq_cuda as gpu

            for layer, _, _, _, _, names, _ in self.layout:
                print(f"Requantizing layer {layer+1}/{self.n_layers}", flush=True)
                arrays = [self.model.bytes(n).reshape(self.n_expert, -1) for n in names]
                for start in range(0, self.n_expert, batch):
                    coded = []
                    for name, raw in zip(names, arrays):
                        t = self.model.where[name][1]
                        x = S._dequantize(
                            raw[start : start + batch].reshape(-1), t.type_name
                        )
                        if not np.isfinite(x).all():
                            raise ValueError(name)
                        coded.append(
                            gpu.quantize(x.reshape(batch, t.shape[1], t.shape[0]))
                        )
                    for group in zip(*coded, strict=True):
                        scales = np.asarray([v[2] for v in group] + [0.0], dtype="<f4")
                        if not np.isfinite(scales).all() or min(scales[:3]) <= 0:
                            raise ValueError("bad scale")
                        data = (
                            b"".join(ck.nvfp4_rows(v[0], v[1]).tobytes() for v in group)
                            + scales.tobytes()
                        )
                        if len(data) != self.blob:
                            raise ValueError("bad expert size")
                        yield data

    S.Experts = ExpertPack


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("basalt", type=Path)
    parser.add_argument("normalized", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--batch", type=int, choices=[1, 2, 4, 8, 16], default=8)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    tools = args.basalt.resolve() / "tools"
    sys.path[:0] = [str(tools / "convert"), str(tools)]
    import convert

    install(convert, args.batch)
    src = args.normalized / "sweetand-00001-of-00002.gguf"
    dst = args.out.resolve()
    if dst.exists():
        raise FileExistsError(dst)
    if not args.dry_run and not (args.normalized / "verified.json").is_file():
        raise ValueError("missing input receipt")
    if not args.dry_run:
        receipt = json.loads((args.normalized / "verified.json").read_text())
        for i in (1, 2):
            p = args.normalized / f"sweetand-0000{i}-of-00002.gguf"
            with p.open("rb") as f:
                if hashlib.file_digest(f, "sha256").hexdigest() != receipt[p.name]:
                    raise ValueError(p.name)
    sys.argv = [
        "convert.py",
        "--gguf",
        str(src),
        "--no-vision",
        "--compat-bf16",
        "--name",
        "Qwen4-35B-A3B-1C-sweetand-Q4KM-to-NVFP4",
        "--out",
        str(dst),
    ]
    if args.dry_run:
        sys.argv.append("--dry-run")
    convert.main()


if __name__ == "__main__":
    main()
