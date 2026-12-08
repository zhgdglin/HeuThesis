# -*- coding: utf-8 -*-
"""导出单帧或多帧与第 3 章仿真同口径的 SFH-MFSK 通信信号为 16-bit PCM WAV 文件。"""

from __future__ import annotations

import math
import os
import wave

import numpy as np

from sim_sfh_mfsk import (
    CONFIG,
    build_frame,
    hop_frequencies,
    hopping_sequence,
)


def make_cfg(fs: float | None = None, n_bytes: int | None = None) -> dict:
    """基于第 3 章 CONFIG 复制并重算指定采样率与字节数对应的衍生字段。"""
    cfg = dict(CONFIG)
    if fs is not None:
        cfg["fs"] = float(fs)
    if n_bytes is not None:
        n_bits = int(n_bytes) * 8
        cfg["nd"] = n_bits // cfg["nbits_hop"]
        cfg["nd_hop"] = int(math.ceil(cfg["nd"] / cfg["n_sym_hop"]))
    cfg["nsamp_hop"] = int(round(cfg["th"] * cfg["fs"]))
    cfg["nsamp_on"] = int(round(cfg["t_on"] * cfg["fs"]))
    cfg["nsamp_sym"] = int(round(cfg["ts"] * cfg["fs"]))
    cfg["nsamp_guard"] = cfg["nsamp_sym"] - cfg["nsamp_on"]
    return cfg


def _write_pcm16_wav(out_path: str, signal: np.ndarray, fs: float, scale: float = 0.9) -> int:
    peak = float(np.max(np.abs(signal)))
    if peak > 0:
        signal = signal / peak * scale
    pcm16 = np.clip(np.round(signal * 32767.0), -32768, 32767).astype("<i2")

    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    fs_int = int(round(fs))
    with wave.open(out_path, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(fs_int)
        wf.writeframes(pcm16.tobytes())
    return len(pcm16)


def export_one_frame(
    out_path: str,
    fs: float | None = None,
    n_bytes: int | None = None,
    k0: int = 0,
    scale: float = 0.9,
) -> dict:
    """生成一帧 SFH-MFSK 实信号并写入单声道 16-bit PCM WAV 文件。"""
    cfg = make_cfg(fs=fs, n_bytes=n_bytes)
    rng = np.random.default_rng(cfg["seed"])
    n_bits = cfg["nd"] * cfg["nbits_hop"]
    bits = rng.integers(0, 2, size=n_bits).tolist()

    total_hops = cfg["ns"] + cfg["nd_hop"]
    pattern = hopping_sequence(
        max(15, total_hops + k0 + 2),
        cfg["n_f"],
        d_min=2,
        seed=cfg["seed"],
    )
    freqs = hop_frequencies(cfg)

    frame_c = build_frame(bits, pattern, k0, cfg, freqs)
    n_samp = _write_pcm16_wav(out_path, np.real(frame_c), cfg["fs"], scale=scale)
    fs_int = int(round(cfg["fs"]))
    hex_bytes = [
        f"{int(''.join(map(str, bits[i : i + 8])), 2):02X}"
        for i in range(0, n_bits, 8)
    ]

    return {
        "path": out_path,
        "fs": fs_int,
        "n_samples": n_samp,
        "duration_s": n_samp / fs_int,
        "n_bits": n_bits,
        "n_bytes": n_bits // 8,
        "nd": cfg["nd"],
        "nd_hop": cfg["nd_hop"],
        "pattern": pattern[k0 : k0 + total_hops].tolist(),
        "freqs_hz": freqs.tolist(),
        "hex_bytes": hex_bytes,
    }


def export_multi_frames(
    out_path: str,
    n_frames: int = 8,
    n_bytes: int = 10,
    fs: float = 96000.0,
    inter_frame_gap_s: float = 0.200,
    k0: int = 0,
    scale: float = 0.9,
) -> dict:
    """连续生成 n_frames 帧每帧 n_bytes 字节的 SFH-MFSK 信号并写入 WAV。"""
    cfg = make_cfg(fs=fs, n_bytes=n_bytes)
    rng = np.random.default_rng(cfg["seed"])
    n_bits = cfg["nd"] * cfg["nbits_hop"]
    total_hops = cfg["ns"] + cfg["nd_hop"]
    pattern = hopping_sequence(
        max(15, total_hops + k0 + 2),
        cfg["n_f"],
        d_min=2,
        seed=cfg["seed"],
    )
    freqs = hop_frequencies(cfg)

    gap_samp = int(round(inter_frame_gap_s * cfg["fs"]))
    gap = np.zeros(gap_samp, dtype=float)
    segments = []
    frames_meta = []
    cursor = 0
    for f_idx in range(n_frames):
        bits = rng.integers(0, 2, size=n_bits).tolist()
        sig = np.real(build_frame(bits, pattern, k0, cfg, freqs))
        segments.append(sig)
        hex_str = " ".join(
            f"{int(''.join(map(str, bits[i : i + 8])), 2):02X}"
            for i in range(0, n_bits, 8)
        )
        frames_meta.append(
            {
                "frame": f_idx + 1,
                "start_sample": cursor,
                "start_s": cursor / cfg["fs"],
                "len_samples": len(sig),
                "bits": bits,
                "hex": hex_str,
            }
        )
        cursor += len(sig)
        if f_idx < n_frames - 1 and gap_samp > 0:
            segments.append(gap)
            cursor += gap_samp

    full_sig = np.concatenate(segments)
    n_samp = _write_pcm16_wav(out_path, full_sig, cfg["fs"], scale=scale)
    fs_int = int(round(cfg["fs"]))
    return {
        "path": out_path,
        "fs": fs_int,
        "n_frames": n_frames,
        "n_bytes_per_frame": n_bytes,
        "inter_frame_gap_s": inter_frame_gap_s,
        "n_samples": n_samp,
        "duration_s": n_samp / fs_int,
        "frames": frames_meta,
    }


if __name__ == "__main__":
    here = os.path.dirname(os.path.abspath(__file__))
    root = os.path.abspath(os.path.join(here, "..", ".."))

    out_wav = os.path.join(root, "data", "sfh_mfsk_8frames_10B_96kHz.wav")
    info = export_multi_frames(out_wav, n_frames=8, n_bytes=10, fs=96000.0, inter_frame_gap_s=0.200)
    print(
        f"Exported: {info['path']}\n"
        f"fs={info['fs']} Hz, frames={info['n_frames']}x{info['n_bytes_per_frame']}B, "
        f"gap={info['inter_frame_gap_s']*1000:.0f} ms, samples={info['n_samples']}, dur={info['duration_s']:.3f} s"
    )
    for fm in info["frames"]:
        print(f"  Frame {fm['frame']} @ {fm['start_s']:.3f}s (sample {fm['start_sample']}): {fm['hex']}")
