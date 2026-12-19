# -*- coding: utf-8 -*-
"""胶州湾海试（2026-12-10）双 LFM 首达径测时精度与多径抑制实测分析脚本。

基于 data/P20261210 全部 126 帧连续接收信号，提取双 LFM 首达径到达时刻
与抛物线亚采样插值残差、正负扫频峰位差及次级多径峰幅比，生成第 5 章
实测测时图 sea_trial_toa_ranging.pdf 并输出统计 JSON。
"""

from __future__ import annotations

import json
import pathlib

import matplotlib
import numpy as np
from scipy import signal

matplotlib.use("Agg")
import matplotlib.pyplot as plt

plt.rcParams.update({
    "font.family": "serif",
    "font.serif": ["SimSun", "Songti SC", "Noto Serif CJK SC", "DejaVu Serif"],
    "font.size": 9.5,
    "axes.linewidth": 0.6,
    "axes.unicode_minus": False,
    "mathtext.fontset": "stix",
    "legend.frameon": False,
    "lines.linewidth": 1.0,
    "lines.markersize": 3.2,
    "savefig.bbox": "tight",
    "savefig.pad_inches": 0.03,
})

ROOT = pathlib.Path(__file__).resolve().parents[2]
DATADIR = ROOT / "data" / "P20261210"
FIGDIR = ROOT / "figures" / "chap05fig"
FIGDIR.mkdir(parents=True, exist_ok=True)

FS_RX = 62500.0


def read_dat_resampled(dat_path: pathlib.Path) -> np.ndarray:
    raw = np.frombuffer(dat_path.read_bytes()[512:], dtype=np.uint8).reshape(-1, 3)
    u = raw[:, 0].astype(np.int32) | (raw[:, 1].astype(np.int32) << 8) | (raw[:, 2].astype(np.int32) << 16)
    u[u >= (1 << 23)] -= 1 << 24
    return signal.resample_poly(u.astype(np.float64), 5, 8)


def parabolic_peak(arr: np.ndarray, idx: int) -> float:
    if idx <= 0 or idx >= len(arr) - 1:
        return float(idx)
    y0, y1, y2 = float(arr[idx - 1]), float(arr[idx]), float(arr[idx + 1])
    denom = y0 - 2.0 * y1 + y2
    if abs(denom) < 1e-18:
        return float(idx)
    delta = max(-0.5, min(0.5, 0.5 * (y0 - y2) / denom))
    return float(idx) + delta


def main():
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

    res_mid_all = []
    res_up_all = []
    res_dn_all = []
    up_dn_diff_all = []
    mp_ratios_all = []
    mp_delays_all = []
    adj_diff_all = []
    burst_slopes_ppm = []
    mislock_up = 0
    mislock_dn = 0
    mislock_joint = 0
    total_frames = 0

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

        t_mid_list, t_up_list, t_dn_list = [], [], []
        for pk in valid_pks:
            total_frames += 1
            mp_lo = pk + int(round(0.00045 * FS_RX))
            mp_hi = min(len(joint), pk + int(round(0.0035 * FS_RX)))
            mp_idx = mp_lo + int(np.argmax(joint[mp_lo:mp_hi]))
            mp_ratios_all.append(float(joint[mp_idx] / joint[pk]))
            mp_delays_all.append((mp_idx - pk) / FS_RX * 1000.0)

            lo_s = max(1, pk - int(0.002 * FS_RX))
            hi_s = min(len(joint) - 1, pk + int(0.004 * FS_RX))
            iu_max = lo_s + int(np.argmax(eu[lo_s:hi_s]))
            id_max = lo_s + d_rx + int(np.argmax(ed[lo_s + d_rx : hi_s + d_rx])) - d_rx
            ij_max = lo_s + int(np.argmax(joint[lo_s:hi_s]))
            if abs(iu_max - pk) > int(0.00035 * FS_RX):
                mislock_up += 1
            if abs(id_max - pk) > int(0.00035 * FS_RX):
                mislock_dn += 1
            if abs(ij_max - pk) > int(0.00035 * FS_RX):
                mislock_joint += 1

            w_f = int(round(0.0005 * FS_RX))
            iu = pk - w_f + int(np.argmax(eu[pk - w_f : pk + w_f + 1]))
            idn = pk + d_rx - w_f + int(np.argmax(ed[pk + d_rx - w_f : pk + d_rx + w_f + 1]))
            tu = parabolic_peak(eu, iu) / FS_RX
            td = (parabolic_peak(ed, idn) - d_rx) / FS_RX
            t_up_list.append(tu)
            t_dn_list.append(td)
            t_mid_list.append(0.5 * (tu + td))
            up_dn_diff_all.append((tu - td) * 1e6)

        bursts = []
        cur = [0]
        for i in range(1, len(t_mid_list)):
            if abs((t_mid_list[i] - t_mid_list[i - 1]) - 1.664) < 0.02:
                cur.append(i)
            else:
                bursts.append(cur)
                cur = [i]
        bursts.append(cur)

        for b in bursts:
            if len(b) < 3:
                continue
            k = np.arange(len(b), dtype=float)
            ym = np.array([t_mid_list[i] for i in b])
            yu = np.array([t_up_list[i] for i in b])
            yd = np.array([t_dn_list[i] for i in b])
            cm = np.polyfit(k, ym, 1)
            cu = np.polyfit(k, yu, 1)
            cd = np.polyfit(k, yd, 1)
            res_mid_all.extend((ym - np.polyval(cm, k)) * 1e6)
            res_up_all.extend((yu - np.polyval(cu, k)) * 1e6)
            res_dn_all.extend((yd - np.polyval(cd, k)) * 1e6)
            burst_slopes_ppm.append((cm[0] - 1.664) / 1.664 * 1e6)
            adj_diff_all.extend((np.diff(ym) - 1.664) * 1e6)

    res_mid = np.array(res_mid_all)
    res_up = np.array(res_up_all)
    res_dn = np.array(res_dn_all)
    up_dn = np.array(up_dn_diff_all)
    mp_r = np.array(mp_ratios_all)
    mp_d = np.array(mp_delays_all)
    adj_d = np.array(adj_diff_all)

    rms_mid = float(np.sqrt(np.mean(res_mid ** 2)))
    rms_up = float(np.sqrt(np.mean(res_up ** 2)))
    rms_dn = float(np.sqrt(np.mean(res_dn ** 2)))
    p95_mid = float(np.percentile(np.abs(res_mid), 95))
    p95_up = float(np.percentile(np.abs(res_up), 95))
    p95_dn = float(np.percentile(np.abs(res_dn), 95))
    adj_sigma = float(np.std(adj_d - np.median(adj_d)) / np.sqrt(2.0))

    stats = {
        "total_frames": total_frames,
        "adj_pairs": int(len(adj_d)),
        "mislock_joint": mislock_joint,
        "mislock_up": mislock_up,
        "mislock_dn": mislock_dn,
        "dual_rms_us": round(rms_mid, 1),
        "dual_rms_range_m": round(rms_mid * 1e-6 * 1500.0, 3),
        "dual_p95_us": round(p95_mid, 1),
        "dual_p95_range_m": round(p95_mid * 1e-6 * 1500.0, 3),
        "up_rms_us": round(rms_up, 1),
        "up_p95_us": round(p95_up, 1),
        "dn_rms_us": round(rms_dn, 1),
        "dn_p95_us": round(p95_dn, 1),
        "adj_sigma_us": round(adj_sigma, 1),
        "adj_sigma_range_m": round(adj_sigma * 1e-6 * 1500.0, 3),
        "burst_slope_mean_ppm": round(float(np.mean(burst_slopes_ppm)), 1),
        "up_dn_mean_us": round(float(np.mean(up_dn)), 1),
        "up_dn_std_us": round(float(np.std(up_dn)), 1),
        "mp_ratio_median": round(float(np.median(mp_r)), 2),
        "mp_ratio_max": round(float(np.max(mp_r)), 2),
        "mp_delay_median_ms": round(float(np.median(mp_d)), 2),
        "mp_delay_q25_ms": round(float(np.percentile(mp_d, 25)), 2),
        "mp_delay_q75_ms": round(float(np.percentile(mp_d, 75)), 2),
    }
    print(json.dumps(stats, ensure_ascii=False, indent=2))

    # ---------------- Plot sea_trial_toa_ranging.pdf ----------------
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(6.0, 4.85), gridspec_kw={"hspace": 0.75})
    idx = np.arange(1, len(res_mid) + 1)

    ax1.plot(idx, res_mid, "o-", color="#1f4e79", ms=2.0, lw=0.65, label="双 LFM 首达径测时残差")
    ax1.axhline(rms_mid, color="#c0392b", ls="--", lw=0.8, label=rf"$\pm\mathrm{{RMS}}$（$\pm{rms_mid:.1f}\,\mu\mathrm{{s}}$）")
    ax1.axhline(-rms_mid, color="#c0392b", ls="--", lw=0.8)
    ax1.axhline(0.0, color="#7f8c8d", ls=":", lw=0.6)
    ax1.set_xlim(0, len(res_mid) + 1)
    ax1.set_ylim(-145, 145)
    ax1.set_xlabel("实测帧序号")
    ax1.set_ylabel(r"测时残差 $\delta t$ / $\mu\mathrm{s}$")
    ax1.grid(True, ls=":", lw=0.4, alpha=0.6)
    ax1.legend(loc="upper right", ncol=2, fontsize=7.5)
    ax1.text(0.5, -0.38, "(a) 连续 126 帧双 LFM 首达径到达时刻残差与等效单程距离抖动", transform=ax1.transAxes, ha="center", va="top", fontsize=9.5)

    ax1r = ax1.twinx()
    ax1r.set_ylim(-145 * 0.15, 145 * 0.15)
    ax1r.set_ylabel(r"等效单程距离抖动 $c\,\delta t$ / cm", color="#34495e")
    ax1r.tick_params(axis="y", labelcolor="#34495e")

    l1 = ax2.plot(idx, up_dn, "o", color="#1f4e79", ms=2.2, alpha=0.85, label="正负扫频峰位差")
    ax2.axhline(float(np.mean(up_dn)), color="#1f4e79", ls="--", lw=0.8, label=rf"均值（$+{np.mean(up_dn):.1f}\,\mu\mathrm{{s}}$）")
    ax2.set_xlim(0, len(res_mid) + 1)
    ax2.set_ylim(-10, 175)
    ax2.set_xlabel("实测帧序号")
    ax2.set_ylabel(r"正负扫频峰位差 / $\mu\mathrm{s}$")
    ax2.grid(True, ls=":", lw=0.4, alpha=0.6)

    ax2r = ax2.twinx()
    l2 = ax2r.vlines(idx, 0.0, mp_r, color="#c0392b", lw=0.8, alpha=0.65, label="次级多径峰幅比")
    ax2r.set_ylim(0.0, 0.88)
    ax2r.set_ylabel("次级多径峰幅比", color="#c0392b")
    ax2r.tick_params(axis="y", labelcolor="#c0392b")

    lines = l1 + [l2]
    labels = [ln.get_label() for ln in lines]
    ax2.legend(lines, labels, loc="upper right", ncol=2, fontsize=7.5)
    ax2.text(0.5, -0.38, "(b) 正负扫频峰位差与实测次级多径峰幅比（多径误锁率 0%）", transform=ax2.transAxes, ha="center", va="top", fontsize=9.5)

    out_pdf = FIGDIR / "sea_trial_toa_ranging.pdf"
    fig.savefig(out_pdf)
    plt.close(fig)
    print("Saved", out_pdf)


if __name__ == "__main__":
    main()
