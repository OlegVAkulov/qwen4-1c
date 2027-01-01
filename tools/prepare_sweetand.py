"""Prepare the two pinned GGUF inputs. Python 3.11+, NumPy and a local Basalt checkout."""

from pathlib import Path
import sys, struct, json, hashlib, shutil, argparse
import numpy as np


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def prepare():
    if not __debug__:
        raise RuntimeError("validation requires Python without -O")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("basalt", type=Path)
    parser.add_argument("model", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    model, out = args.model, args.out
    sys.path.insert(0, str(args.basalt.resolve() / "tools"))
    from gguf_reader import GGUFFile

    files = json.loads(
        (Path(__file__).resolve().parents[1] / "docs/source-manifest.json").read_text()
    )["source_files"]
    out.mkdir(exist_ok=True)
    if (out / "verified.json").exists():
        raise FileExistsError(out / "verified.json")

    def get(name):
        p = model / name
        if (
            p.stat().st_size != files[name]["bytes"]
            or digest(p) != files[name]["sha256"]
        ):
            raise ValueError(f"wrong source {name}")
        return GGUFFile(p)

    g, h = [get(k) for k in sorted(files, reverse=True)]
    assert (
        len(h.tensors) == 1
        and h.tensors[0].type_id == 43
        and h.tensors[0].shape == [128, 160003584]
    )
    assert all(
        g.metadata[k] == v
        for k, v in h.metadata.items()
        if k.startswith("qwen4exp.ple.")
    )
    (sc,) = g.find("per_layer_token_embd.scale")
    assert sc.shape == [1] and sc.type_id == 0

    def string(s):
        return struct.pack("<Q", len(s)) + s.encode()

    def header(src, i):
        with src.path.open("rb") as f:
            f.seek(24)
            for _ in src.metadata:
                src._str(f)
                src._value(f)
            end = f.tell()
            f.seek(24)
            kv = f.read(end - 24)
        for key, ty, fmt, val in [
            ("split.count", 2, "H", 2),
            ("split.no", 2, "H", i),
            ("split.tensors.count", 5, "i", len(g.tensors)),
        ]:
            assert key not in src.metadata
            kv += string(key) + struct.pack("<I" + fmt, ty, val)
        ts = [t for t in src.tensors if t != sc]
        raw = struct.pack("<4sIQQ", b"GGUF", 3, len(ts), len(src.metadata) + 3) + kv
        for t in ts:
            raw += (
                string(t.name)
                + struct.pack("<I", len(t.shape))
                + struct.pack("<" + "Q" * len(t.shape), *t.shape)
                + struct.pack("<IQ", 8 if i else t.type_id, t.offset)
            )
        return raw + b"\0" * (-len(raw) % 32)

    for i, s in enumerate([g, h]):
        hdr = header(s, i)
        target = out / f"sweetand-0000{i+1}-of-00002.gguf"
        size = len(hdr) + (
            128 * 160003584 // 32 * 34
            if i
            else files[next(k for k in files if k.startswith("qwen"))]["bytes"]
            - g.data_start
        )
        tmp = target.with_suffix(".tmp")
        if target.exists():
            raise FileExistsError(target)
        with tmp.open("xb") as d, s.path.open("rb") as f:
            d.write(hdr)
            f.seek(s.data_start)
            if not i:
                shutil.copyfileobj(f, d, 8 << 20)
            else:
                with g.path.open("rb") as r:
                    r.seek(g.data_start + sc.offset)
                    (scale,) = struct.unpack("<f", r.read(4))
                assert scale == 0.005126953125
                print("scale", scale, flush=True)
                convert(f, d, scale)
        assert tmp.stat().st_size == size and GGUFFile(tmp).data_start == len(hdr)
        tmp.replace(target)
        print(target, size, flush=True)

    (out / "verified.json").write_text(
        json.dumps(
            {p.name: digest(p) for p in sorted(out.glob("sweetand-*.gguf"))}, indent=2
        ),
        encoding="utf8",
    )


def convert(f, d, scale):
    code = np.arange(256)
    e = (code >> 3) & 15
    m = code & 7
    lut = (
        np.where(code < 128, 1, -1)
        * np.where(e == 0, m / 512.0, (1 + m / 8.0) * np.exp2(e - 7))
        * scale
    ).astype("f4")
    lut[[127, 255]] = np.nan
    peak = err = 0
    while buf := f.read(4194304):
        a = lut[np.frombuffer(buf, dtype="u1")].reshape(-1, 32)
        if not np.isfinite(a).all():
            raise ValueError("non-finite E4M3 value")
        step = np.abs(a).max(axis=1) / 127
        q = np.rint(a / np.where(step > 0, step, 1)[:, None]).astype("i1")
        packed = np.empty((len(step), 34), dtype="u1")
        packed[:, :2] = step.astype("<f2").view("u1").reshape(-1, 2)
        packed[:, 2:] = q
        packed.tofile(d)
        peak = max(peak, float(np.abs(a).max()))
        err = max(
            err, float(np.abs(a - q * step.astype("f2").astype("f4")[:, None]).max())
        )
    print("peak, max abs error", peak, err, flush=True)


if __name__ == "__main__":
    prepare()
