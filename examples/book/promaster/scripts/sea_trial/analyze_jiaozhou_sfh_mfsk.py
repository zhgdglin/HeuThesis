# -*- coding: utf-8 -*-
"""胶州湾海试（2026-12-10, P20261210）SFH-MFSK 实测数据处理与绘图脚本。

读取 data/P20261210/P10_123246.dat、P10_123446.dat、P10_123646.dat
（原始 24 位有符号小端采样，fs = 100 kHz），以 data/zdl.wav（8 帧循环，
10 字节/帧，40 符号/帧，每跳 2 符号，d_min = 2 kHz）为发送真值基准，
重采样至 62.5 kHz 后执行第 3 章双 LFM 联合同步与四通道并行自适应 Notch
非相干解调（同步对照 FFT 非相干判决），生成第 5 章所需的 3 幅实测图与
统计 JSON。
"""

from __future__ import annotations

import json
import os
import pathlib
import wave

import matplotlib
import numpy as np
from scipy import signal

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker

plt.rcParams.update({
    "font.family": "serif",
    "font.serif": ["SimSun", "Songti SC", "Noto Serif CJK SC", "DejaVu Serif"],
    "font.size": 9.5,
    "axes.linewidth": 0.6,
    "axes.unicode_minus": False,
    "mathtext.fontset": "stix",
    "legend.frameon": False,
    "lines.linewidth": 1.0,
    "lines.markersize": 3.5,
    "savefig.bbox": "tight",
    "savefig.pad_inches": 0.03,
})

ROOT = pathlib.Path(__file__).resolve().parents[2]
DATADIR = ROOT / "data" / "P20261210"
FIGDIR = ROOT / "figures" / "chap05fig"
OUTDIR = pathlib.Path(__file__).resolve().parent
SCRATCH = pathlib.Path(
    r"C:\Users\admin\.gemini\antigravity\brain\5ff3d3a9-2d60-4ec2-954c-c806f015fb61\scratch"
)
FIGDIR.mkdir(parents=True, exist_ok=True)
SCRATCH.mkdir(parents=True, exist_ok=True)

FS_RX = 62500.0
HOP_BASE = np.array([9000.0, 10000.0, 11000.0, 12000.0])
FREQS_ALL = np.array([fh + i * 250.0 for fh in HOP_BASE for i in range(4)])
GRAY_BITS = np.array([[0, 0], [0, 1], [1, 1], [1, 0]], dtype=int)


def load_ground_truth(wav_path: pathlib.Path):
    with wave.open(str(wav_path), "rb") as wf:
        fs_w = wf.getframerate()
        zw = np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16).astype(np.float64) / 32768.0

    gt_syms = []
    hop_seq = None
    for fidx in range(8):
        t0 = fidx * 1.664
        hops, syms = [], []
        for k in range(40):
            i0 = int(round((t0 + 0.264 + k * 0.030 + 0.002) * fs_w))
            i1 = int(round((t0 + 0.264 + k * 0.030 + 0.018) * fs_w))
            seg = zw[i0:i1]
            t = np.arange(len(seg)) / fs_w
            pows = [np.abs(np.vdot(np.exp(1j * 2 * np.pi * f * t), seg)) ** 2 for f in FREQS_ALL]
            idx = int(np.argmax(pows))
            hops.append(idx // 4)
            syms.append(idx % 4)
        if hop_seq is None:
            hop_seq = hops[::2]
        gt_syms.append(np.array(syms, dtype=int))
    return hop_seq, np.array(gt_syms, dtype=int)


def read_dat_resampled(dat_path: pathlib.Path) -> np.ndarray:
    raw = np.frombuffer(dat_path.read_bytes()[512:], dtype=np.uint8).reshape(-1, 3)
    u = raw[:, 0].astype(np.int32) | (raw[:, 1].astype(np.int32) << 8) | (raw[:, 2].astype(np.int32) << 16)
    u[u >= (1 << 23)] -= 1 << 24
    return signal.resample_poly(u.astype(np.float64), 5, 8)


def demod_fft(xf: np.ndarray, start_idx: int, hop_seq: list[int], fs: float = FS_RX) -> np.ndarray:
    n_pre = int(round(0.264 * fs))
    ns_sym = int(round(0.030 * fs))
    n_on = int(round(0.020 * fs))
    t = np.arange(n_on) / fs
    preds = np.zeros(40, dtype=int)
    for k in range(40):
        f0 = HOP_BASE[hop_seq[k // 2]]
        i0 = start_idx + n_pre + k * ns_sym
        seg = xf[i0 : i0 + n_on]
        pows = [np.abs(np.vdot(np.exp(1j * 2 * np.pi * (f0 + i * 250.0) * t), seg)) ** 2 for i in range(4)]
        preds[k] = int(np.argmax(pows))
    return preds


def demod_notch(
    xf: np.ndarray,
    start_idx: int,
    hop_seq: list[int],
    fs: float = FS_RX,
    mu: float = 1.0 / 128.0,
    return_traj: bool = False,
):
    n_pre = int(round(0.264 * fs))
    ns_sym = int(round(0.030 * fs))
    n_on = int(round(0.020 * fs))
    preds = np.zeros(40, dtype=int)
    trajs = [] if return_traj else None
    for k in range(40):
        f0 = HOP_BASE[hop_seq[k // 2]]
        freqs = f0 + np.arange(4) * 250.0
        i0 = start_idx + n_pre + k * ns_sym
        seg_full = xf[i0 : i0 + ns_sym]
        seg = seg_full[:n_on]
        s_rms = np.sqrt(np.mean(seg ** 2)) + 1e-12
        d = seg_full / s_rms
        t = np.arange(len(seg_full)) / fs
        c = np.cos(2 * np.pi * np.outer(freqs, t))
        s = np.sin(2 * np.pi * np.outer(freqs, t))
        w1 = np.zeros(4)
        w2 = np.zeros(4)
        env_sum = np.zeros(4)
        half = n_on // 2
        if return_traj and k < 4:
            traj_k = np.zeros((4, len(seg_full)))
        for n in range(len(seg_full)):
            y = w1 * c[:, n] + w2 * s[:, n]
            e = d[n] - y
            if n < n_on:
                w1 += mu * e * c[:, n]
                w2 += mu * e * s[:, n]
            else:
                # 保护间隔内停止权值更新（或衰减观察），这里继续更新以展示回落
                w1 += mu * e * c[:, n]
                w2 += mu * e * s[:, n]
            env = np.sqrt(w1 ** 2 + w2 ** 2)
            if half <= n < n_on:
                env_sum += env
            if return_traj and k < 4:
                traj_k[:, n] = env
        preds[k] = int(np.argmax(env_sum))
        if return_traj and k < 4:
            trajs.append(traj_k)
    if return_traj:
        return preds, np.concatenate(trajs, axis=1)
    return preds


def bit_errors(pred: np.ndarray, truth: np.ndarray) -> int:
    return int(np.sum(GRAY_BITS[pred] != GRAY_BITS[truth]))


def save_fig(fig: plt.Figure, name: str):
    pdf_path = FIGDIR / f"{name}.pdf"
    png_path = SCRATCH / f"{name}.png"
    fig.savefig(pdf_path)
    fig.savefig(png_path, dpi=200)
    plt.close(fig)


def main():
    hop_seq, gt_syms = load_ground_truth(ROOT / "data" / "zdl.wav")

    tp = 0.128
    t_t = np.arange(int(round(tp * FS_RX))) / FS_RX
    k_lfm = 4000.0 / tp
    up_c = np.exp(1j * 2 * np.pi * (9000.0 * t_t + 0.5 * k_lfm * t_t ** 2))
    dn_c = np.exp(1j * 2 * np.pi * (13000.0 * t_t - 0.5 * k_lfm * t_t ** 2))
    up_c /= np.linalg.norm(up_c)
    dn_c /= np.linalg.norm(dn_c)
    d_rx = int(round(0.132 * FS_RX))
    sos = signal.butter(4, [8800, 13200], btype="bandpass", fs=FS_RX, output="sos")

    files = ["P10_123246.dat", "P10_123446.dat", "P10_123646.dat"]
    summary = {"files": {}, "total": {}}

    all_psr = []
    all_snr = []
    file_boundaries = []

    tot_frames = 0
    tot_bits = 0
    tot_err_notch = 0
    tot_err_fft = 0
    tot_ok_notch = 0
    tot_ok_fft = 0
    tot_band_err_notch = np.zeros(4, dtype=int)
    tot_band_err_fft = np.zeros(4, dtype=int)
    tot_band_bits = np.zeros(4, dtype=int)

    rep_frame_wave = None
    rep_sync_win = None
    rep_notch_traj = None
    rep_notch_syms = None

    for fname in files:
        x625 = read_dat_resampled(DATADIR / fname)
        xf = signal.sosfilt(sos, x625)
        eu = np.abs(signal.fftconvolve(xf, np.conj(up_c[::-1]), mode="valid"))
        ed = np.abs(signal.fftconvolve(xf, np.conj(dn_c[::-1]), mode="valid"))
        ln = min(len(eu), len(ed) - d_rx)
        joint = eu[:ln] + ed[d_rx : d_rx + ln]
        med = float(np.median(joint))
        psr = joint / (med + 1e-12)
        pks, _ = signal.find_peaks(psr, height=15.0, distance=int(1.2 * FS_RX))
        valid_pks = [int(pk) for pk in pks if pk + int(1.464 * FS_RX) < len(xf)]

        f_err_n, f_err_f = 0, 0
        f_ok_n, f_ok_f = 0, 0
        f_psr, f_snr = [], []

        for idx_f, pk in enumerate(valid_pks):
            f_psr.append(float(psr[pk]))
            all_psr.append(float(psr[pk]))
            if pk > int(0.2 * FS_RX):
                n_pow = np.mean(xf[pk - int(0.18 * FS_RX) : pk - int(0.03 * FS_RX)] ** 2)
                s_pow = np.mean(xf[pk + int(0.264 * FS_RX) : pk + int(1.40 * FS_RX)] ** 2)
                snr_val = float(10.0 * np.log10(max(s_pow - n_pow, 1e-12) / (n_pow + 1e-12)))
            else:
                snr_val = float(np.nan)
            f_snr.append(snr_val)
            all_snr.append(snr_val)

            pred_f = demod_fft(xf, pk, hop_seq)
            if fname == "P10_123246.dat" and idx_f == 0:
                pred_n, rep_notch_traj = demod_notch(xf, pk, hop_seq, return_traj=True)
                rep_frame_wave = xf[pk : pk + int(round(1.464 * FS_RX))].copy()
                w0 = pk - int(round(0.006 * FS_RX))
                w1 = pk + int(round(0.014 * FS_RX))
                rep_sync_win = (
                    (np.arange(w0, w1) - pk) / FS_RX * 1000.0,
                    eu[w0:w1].copy(),
                    ed[w0 + d_rx : w1 + d_rx].copy(),
                    joint[w0:w1].copy(),
                )
            else:
                pred_n = demod_notch(xf, pk, hop_seq)

            errs_f = [bit_errors(pred_f, gt_syms[j]) for j in range(8)]
            best_j = int(np.argmin(errs_f))
            bf = errs_f[best_j]
            bn = bit_errors(pred_n, gt_syms[best_j])
            if fname == "P10_123246.dat" and idx_f == 0:
                rep_notch_syms = gt_syms[best_j][:4].copy()

            f_err_f += bf
            f_err_n += bn
            if bf == 0:
                f_ok_f += 1
            if bn == 0:
                f_ok_n += 1

            for k in range(40):
                hb = hop_seq[k // 2]
                tot_band_bits[hb] += 2
                tot_band_err_fft[hb] += int(np.sum(GRAY_BITS[pred_f[k]] != GRAY_BITS[gt_syms[best_j][k]]))
                tot_band_err_notch[hb] += int(np.sum(GRAY_BITS[pred_n[k]] != GRAY_BITS[gt_syms[best_j][k]]))

        nf = len(valid_pks)
        nb = nf * 80
        tot_frames += nf
        tot_bits += nb
        tot_err_notch += f_err_n
        tot_err_fft += f_err_f
        tot_ok_notch += f_ok_n
        tot_ok_fft += f_ok_f
        file_boundaries.append(tot_frames)

        summary["files"][fname] = {
            "frames": nf,
            "bits": nb,
            "mean_snr_db": round(float(np.nanmean(f_snr)), 2),
            "psr_min": round(float(np.min(f_psr)), 1),
            "psr_max": round(float(np.max(f_psr)), 1),
            "notch_bit_errors": f_err_n,
            "notch_ber": f_err_n / nb,
            "notch_ok_frames": f_ok_n,
            "notch_frame_rate": f_ok_n / nf,
            "fft_bit_errors": f_err_f,
            "fft_ber": f_err_f / nb,
            "fft_ok_frames": f_ok_f,
            "fft_frame_rate": f_ok_f / nf,
        }

    p_f_notch = tot_ok_notch / tot_frames
    p_f_fft = tot_ok_fft / tot_frames
    summary["total"] = {
        "frames": tot_frames,
        "bits": tot_bits,
        "notch_bit_errors": tot_err_notch,
        "notch_ber": tot_err_notch / tot_bits,
        "notch_ok_frames": tot_ok_notch,
        "notch_frame_rate": p_f_notch,
        "notch_2retx_rate": 1.0 - (1.0 - p_f_notch) ** 3,
        "fft_bit_errors": tot_err_fft,
        "fft_ber": tot_err_fft / tot_bits,
        "fft_ok_frames": tot_ok_fft,
        "fft_frame_rate": p_f_fft,
        "fft_2retx_rate": 1.0 - (1.0 - p_f_fft) ** 3,
        "per_band_bits": tot_band_bits.tolist(),
        "per_band_err_notch": tot_band_err_notch.tolist(),
        "per_band_ber_notch": [float(tot_band_err_notch[i] / tot_band_bits[i]) for i in range(4)],
        "per_band_err_fft": tot_band_err_fft.tolist(),
        "per_band_ber_fft": [float(tot_band_err_fft[i] / tot_band_bits[i]) for i in range(4)],
    }

    (OUTDIR / "sea_trial_summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print(json.dumps(summary, indent=2, ensure_ascii=False))

    # ---------------- 图 1：典型海试接收单帧波形与时频图 ----------------
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(6.0, 4.95), sharex=False, gridspec_kw={"height_ratios": [1, 1.35], "hspace": 0.62})
    t_wave = np.arange(len(rep_frame_wave)) / FS_RX
    w_norm = rep_frame_wave / (np.max(np.abs(rep_frame_wave)) + 1e-12)
    ax1.plot(t_wave, w_norm, color="#1f4e79", lw=0.45)
    ax1.axvline(0.264, color="#c0392b", ls="--", lw=0.8)
    ax1.text(0.132, 0.88, "双 LFM 前导", ha="center", va="top", fontsize=8, color="#c0392b")
    ax1.text(0.86, 0.88, "20 跳 SFH-MFSK 数据段", ha="center", va="top", fontsize=8, color="#1f4e79")
    ax1.set_ylabel("归一化幅度")
    ax1.set_xlabel("时间 / s")
    ax1.set_xlim(0.0, 1.464)
    ax1.set_ylim(-1.12, 1.12)
    ax1.grid(True, ls=":", lw=0.4, alpha=0.6)
    ax1.text(0.5, -0.44, "(a) 典型实测单帧时域波形", transform=ax1.transAxes, ha="center", va="top", fontsize=9.5)

    f_stft, t_stft, Zxx = signal.stft(rep_frame_wave, fs=FS_RX, window="hann", nperseg=512, noverlap=448)
    f_mask = (f_stft >= 8500) & (f_stft <= 13500)
    S_db = 20.0 * np.log10(np.abs(Zxx[f_mask, :]) / (np.max(np.abs(Zxx[f_mask, :])) + 1e-12) + 1e-6)
    im = ax2.pcolormesh(t_stft, f_stft[f_mask] / 1000.0, S_db, shading="auto", cmap="viridis", vmin=-40, vmax=0, rasterized=True)
    ax2.axvline(0.264, color="white", ls="--", lw=0.8)
    ax2.set_ylabel("频率 / kHz")
    ax2.set_xlabel("时间 / s")
    ax2.set_xlim(0.0, 1.464)
    ax2.text(0.5, -0.34, "(b) 9–13 kHz 通带时频谱（相对能量 / dB）", transform=ax2.transAxes, ha="center", va="top", fontsize=9.5)
    cb = fig.colorbar(im, ax=[ax1, ax2], pad=0.02, fraction=0.028)
    cb.set_label("相对幅度 / dB", fontsize=8.5)
    save_fig(fig, "sea_trial_rx_spectrogram")

    # ---------------- 图 2：双 LFM 同步相关峰与 126 帧捕获稳健性 ----------------
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(6.0, 4.85), gridspec_kw={"hspace": 0.72})
    dt_ms, eu_w, ed_w, j_w = rep_sync_win
    j_max = np.max(j_w) + 1e-12
    ax1.plot(dt_ms, eu_w / j_max, color="#2980b9", lw=0.9, ls="--", label=r"上扫频 $\rho_+$")
    ax1.plot(dt_ms, ed_w / j_max, color="#27ae60", lw=0.9, ls="-.", label=r"下扫频 $\rho_-$")
    ax1.plot(dt_ms, j_w / j_max, color="#1f2d3d", lw=1.15, label=r"联合包络 $\rho_{\mathrm{joint}}$")
    ax1.axvline(0.0, color="#c0392b", ls=":", lw=0.8)
    ax1.set_xlim(-6.0, 14.0)
    ax1.set_ylim(0.0, 1.08)
    ax1.set_xlabel(r"相对帧起点时间偏移 $\Delta t$ / ms")
    ax1.set_ylabel("归一化相关幅度")
    ax1.grid(True, ls=":", lw=0.4, alpha=0.6)
    ax1.legend(loc="upper right", ncol=3, fontsize=8)
    ax1.text(0.5, -0.38, "(a) 典型实测双 LFM 匹配滤波相关峰及浅海多径结构", transform=ax1.transAxes, ha="center", va="top", fontsize=9.5)

    idx_arr = np.arange(1, tot_frames + 1)
    l1 = ax2.plot(idx_arr, all_psr, "o-", color="#1f4e79", ms=2.2, lw=0.7, label="同步峰中值比 PSR")
    ax2.axhline(15.0, color="#7f8c8d", ls="--", lw=0.75, label="检测门限 (PSR=15)")
    ax2.set_xlabel("实测帧序号")
    ax2.set_ylabel("同步峰中值比 PSR")
    ax2.set_xlim(0, tot_frames + 1)
    ax2.set_ylim(0, 118)
    ax2.grid(True, ls=":", lw=0.4, alpha=0.6)

    ax2r = ax2.twinx()
    l2 = ax2r.plot(idx_arr, all_snr, "s", color="#c0392b", ms=2.0, alpha=0.75, label="带内信噪比")
    ax2r.set_ylabel("带内信噪比 / dB", color="#c0392b")
    ax2r.tick_params(axis="y", labelcolor="#c0392b")
    ax2r.set_ylim(8, 22)
    lines = l1 + l2
    labels = [ln.get_label() for ln in lines]
    ax2.legend(lines, labels, loc="upper right", ncol=2, fontsize=7.5)
    ax2.text(0.5, -0.38, "(b) 连续 126 帧双 LFM 同步峰中值比与带内信噪比", transform=ax2.transAxes, ha="center", va="top", fontsize=9.5)
    save_fig(fig, "sea_trial_sync_multipath")

    # ---------------- 图 3：并行自适应 Notch 包络分离与分频段误码统计 ----------------
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(6.0, 4.85), gridspec_kw={"hspace": 0.72})
    t_traj = np.arange(rep_notch_traj.shape[1]) / FS_RX * 1000.0
    colors_ch = ["#1f4e79", "#c0392b", "#27ae60", "#8e44ad"]
    for i in range(4):
        ax1.plot(t_traj, rep_notch_traj[i], color=colors_ch[i], lw=0.85, label=f"支路 $i={i}$")
    for s_idx in range(4):
        x0 = s_idx * 30.0
        ax1.axvline(x0 + 20.0, color="#7f8c8d", ls="--", lw=0.6)
        if s_idx > 0:
            ax1.axvline(x0, color="#34495e", ls="-", lw=0.6)
        ax1.text(x0 + 10.0, np.max(rep_notch_traj) * 1.04, f"符号{s_idx+1} ($m={rep_notch_syms[s_idx]}$)", ha="center", fontsize=7.5)
    ax1.set_xlim(0, 120.0)
    ax1.set_ylim(0, np.max(rep_notch_traj) * 1.52)
    ax1.set_xlabel("时间（前 4 个符号 / 2 跳）/ ms")
    ax1.set_ylabel("支路包络幅值")
    ax1.grid(True, ls=":", lw=0.4, alpha=0.6)
    ax1.legend(loc="upper center", ncol=4, fontsize=7.5)
    ax1.text(0.5, -0.38, "(a) 实测帧前 4 符号四通道并行自适应 Notch 包络轨迹", transform=ax1.transAxes, ha="center", va="top", fontsize=9.5)

    bands = ["9 kHz", "10 kHz", "11 kHz", "12 kHz"]
    x_b = np.arange(4)
    w_b = 0.34
    ber_n_pct = [100.0 * v for v in summary["total"]["per_band_ber_notch"]]
    ber_f_pct = [100.0 * v for v in summary["total"]["per_band_ber_fft"]]
    b1 = ax2.bar(x_b - w_b / 2, ber_n_pct, width=w_b, color="#1f4e79", label="并行自适应 Notch")
    b2 = ax2.bar(x_b + w_b / 2, ber_f_pct, width=w_b, color="#95a5a6", label="FFT 非相干对照")
    for bar in list(b1) + list(b2):
        h = bar.get_height()
        ax2.text(bar.get_x() + bar.get_width() / 2, h + 0.04, f"{h:.2f}%", ha="center", va="bottom", fontsize=7.5)
    ax2.set_xticks(x_b)
    ax2.set_xticklabels(bands)
    ax2.set_ylabel("分频段误比特率 / %")
    ax2.set_ylim(0, max(ber_n_pct + ber_f_pct) * 1.28)
    ax2.grid(True, axis="y", ls=":", lw=0.4, alpha=0.6)
    ax2.legend(loc="upper left", fontsize=8)
    ax2.text(0.5, -0.26, "(b) 四个跳频子频段实测误比特率分布（126 帧 / 10080 bit）", transform=ax2.transAxes, ha="center", va="top", fontsize=9.5)
    save_fig(fig, "sea_trial_notch_ber")


if __name__ == "__main__":
    main()
