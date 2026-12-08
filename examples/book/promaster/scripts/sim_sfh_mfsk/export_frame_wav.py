# -*- coding: utf-8 -*-
"""导出一帧与第 3 章仿真同口径的 SFH-MFSK 通信信号为 16-bit PCM WAV 文件。"""

from __future__ import annotations

import os
import wave

import numpy as np

from sim_sfh_mfsk import (
    CONFIG,
    build_frame,
    hop_frequencies,
    hopping_sequence,
)


def export_one_frame(out_path: str, k0: int = 0, scale: float = 0.9) -> dict:
    """生成一帧 SFH-MFSK 实信号并写入单声道 16-bit PCM WAV 文件。"""
    rng = np.random.default_rng(CONFIG["seed"])
    n_bits = CONFIG["nd"] * CONFIG["nbits_hop"]
    bits = rng.integers(0, 2, size=n_bits).tolist()

    total_hops = CONFIG["ns"] + CONFIG["nd_hop"]
    pattern = hopping_sequence(
        max(15, total_hops + k0 + 2),
        CONFIG["n_f"],
        d_min=2,
        seed=CONFIG["seed"],
    )
    freqs = hop_frequencies(CONFIG)

    frame_c = build_frame(bits, pattern, k0, CONFIG, freqs)
    signal = np.real(frame_c)
    peak = float(np.max(np.abs(signal)))
    if peak > 0:
        signal = signal / peak * scale
    pcm16 = np.clip(np.round(signal * 32767.0), -32768, 32767).astype("<i2")

    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    fs_int = int(round(CONFIG["fs"]))
    with wave.open(out_path, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(fs_int)
        wf.writeframes(pcm16.tobytes())

    return {
        "path": out_path,
        "fs": fs_int,
        "n_samples": len(pcm16),
        "duration_s": len(pcm16) / fs_int,
        "n_bits": n_bits,
        "pattern": pattern[k0 : k0 + total_hops].tolist(),
        "freqs_hz": freqs.tolist(),
    }


if __name__ == "__main__":
    here = os.path.dirname(os.path.abspath(__file__))
    root = os.path.abspath(os.path.join(here, "..", ".."))
    out_wav = os.path.join(root, "data", "sfh_mfsk_frame.wav")
    info = export_one_frame(out_wav)
    print(f"Exported: {info['path']}")
    print(
        f"fs={info['fs']} Hz, samples={info['n_samples']}, "
        f"duration={info['duration_s']:.3f} s, bits={info['n_bits']}"
    )
    print(f"hop freqs (Hz): {info['freqs_hz']}")
    print(f"frame hop indices ({len(info['pattern'])} hops): {info['pattern']}")
