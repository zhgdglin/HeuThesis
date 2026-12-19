# -*- coding: utf-8 -*-
"""第 4 章测距仿真脚本。

按 body/chap04.tex 中式 (4-13)(4-14)(4-15)(4-16)(4-18)(4-20) 的分层正演与
二分反演实现，生成第 4 章所需的图与表数据。

用法：
    python scripts/sim_ranging/sim_ranging.py

替换实测参数：只需改 profile_*() 与 CONFIG，其余流程不变。

约定与正文一致：z 为深度（向下为正）；theta 为声线与水平方向夹角；
s 为声速；p = cos(theta)/s 为水平慢度；q_i = sin(theta_i)。
"""

from __future__ import annotations

import os
import time

import matplotlib
import numpy as np

matplotlib.use("Agg")
import matplotlib.pyplot as plt

plt.rcParams.update({
    "font.family": "serif",
    "font.serif": ["SimSun", "Songti SC", "Noto Serif CJK SC", "DejaVu Serif"],
    "font.size": 9.5,
    "axes.linewidth": 0.6,
    # SimSun 不含 U+2212，直接写负号会出现替代字形；刻度统一走 mathtext
    "axes.unicode_minus": False,
    "mathtext.fontset": "stix",
    "legend.frameon": False,
    "savefig.bbox": "tight",
    "savefig.pad_inches": 0.02,
})


def sci_axis(ax, axis="y"):
    """对数轴刻度改用 mathtext 的 $10^{-n}$。

    默认的 LogFormatter 以 \\mathdefault 调用正文字体，SimSun 无负号字形，
    会出现替代符号；显式写 mathtext 可绕开该回退。
    """
    a = ax.yaxis if axis == "y" else ax.xaxis
    a.set_major_locator(mticker.LogLocator(base=10.0))
    a.set_major_formatter(
        mticker.FuncFormatter(lambda v, _: r"$10^{%d}$" % int(round(np.log10(v))))
    )
    a.set_minor_formatter(mticker.NullFormatter())

import matplotlib.ticker as mticker

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
FIGDIR = os.path.join(ROOT, "figures", "chap04fig")
DATADIR = os.path.join(ROOT, "data")

# --------------------------------------------------------------------------
# 中国南海实测 CTD 剖面读取（NOAA WOD 原生 ASCII 格式 data/CTDO1111 + CSV 缓存）
# 按第 2 章式 (2-5) Mackenzie 经验公式由温盐深 (T, S, z) 换算声速剖面 c(z)。
# 主仿真剖面：WOD Cast 10461116（1999-05，19.00°N, 118.51°E，南海北部深水盆地，
# 2001 个经质控实测深度层，深度覆盖 1.0–1979.4 m，垂向间距约 1 m）。
# --------------------------------------------------------------------------
IS_ADOPT = 30
SCS_MAIN_UID = 10461116
SCS_ALT_UID = 10458865


def mackenzie_sound_speed(T, S, z):
    """第 2 章式 (2-5)：Mackenzie 海水声速经验公式。"""
    return (
        1449.2
        + 4.6 * T
        - 0.055 * (T ** 2)
        + 2.9e-4 * (T ** 3)
        + (1.34 - 0.01 * T) * (S - 35.0)
        + 0.016 * z
    )


def _r_wod_int(b, p):
    if b[p] == "-":
        return None, p + 1
    n = int(b[p])
    return (0, p + 1) if n == 0 else (int(b[p + 1 : p + 1 + n]), p + 1 + n)


def _r_wod_real(b, p):
    if b[p] == "-":
        return None, p + 1
    tot = int(b[p + 1])
    prec = int(b[p + 2])
    return int(b[p + 3 : p + 3 + tot]) / (10 ** prec), p + 3 + tot


def load_scs_ctd_cast(uid=SCS_MAIN_UID):
    """优先读取 data/scs_ctd_<uid>.csv 缓存；缺失时直接从 data/CTDO1111 解析并缓存。"""
    cache_csv = os.path.join(DATADIR, f"scs_ctd_{uid}.csv")
    if os.path.exists(cache_csv):
        data = np.loadtxt(cache_csv, delimiter=",", skiprows=2)
        return data[:, 0], data[:, 3]

    wod_path = os.path.join(DATADIR, "CTDO1111")
    with open(wod_path, "r", encoding="ascii") as f:
        raw_lines = f.read().splitlines()

    i = 0
    while i < len(raw_lines):
        l0 = raw_lines[i]
        n_len = int(l0[1])
        tot_b = int(l0[2 : 2 + n_len])
        n_lines = (tot_b + 79) // 80
        b = "".join(l.ljust(80) for l in raw_lines[i : i + n_lines])[:tot_b]
        i += n_lines

        p = 1
        _, p = _r_wod_int(b, p)
        cur_uid, p = _r_wod_int(b, p)
        if cur_uid != uid:
            continue

        cc = b[p : p + 2]
        p += 2
        _, p = _r_wod_int(b, p)
        yr, mo, dy = int(b[p : p + 4]), int(b[p + 4 : p + 6]), int(b[p + 6 : p + 8])
        p += 8
        _, p = _r_wod_real(b, p)
        lat, p = _r_wod_real(b, p)
        lon, p = _r_wod_real(b, p)
        nlev, p = _r_wod_int(b, p)
        p += 1
        nvar = int(b[p : p + 2])
        p += 2
        vcodes = []
        for _ in range(nvar):
            vc, p = _r_wod_int(b, p)
            p += 1
            nmeta, p = _r_wod_int(b, p)
            for _ in range(nmeta):
                _, p = _r_wod_int(b, p)
                _, p = _r_wod_real(b, p)
            vcodes.append(vc)
        for _ in range(3):
            nb, p = _r_wod_int(b, p)
            p += nb or 0

        ti, si = vcodes.index(1), vcodes.index(2)
        pts = []
        for _ in range(nlev):
            z, p = _r_wod_real(b, p)
            p += 2
            vs, fs = [], []
            for _ in range(nvar):
                v, p = _r_wod_real(b, p)
                vf = "00"
                if v is not None:
                    vf = b[p : p + 2]
                    p += 2
                vs.append(v)
                fs.append(vf)
            if (
                z is not None
                and vs[ti] is not None
                and vs[si] is not None
                and fs[ti][0] == "0"
                and fs[si][0] == "0"
            ):
                pts.append((z, vs[ti], vs[si]))

        z_arr = np.array([row[0] for row in pts], float)
        T_arr = np.array([row[1] for row in pts], float)
        S_arr = np.array([row[2] for row in pts], float)
        c_arr = mackenzie_sound_speed(T_arr, S_arr, z_arr)
        os.makedirs(DATADIR, exist_ok=True)
        with open(cache_csv, "w", encoding="utf-8") as out:
            out.write(
                f"# WOD Cast {uid}, country={cc}, date={yr:04d}-{mo:02d}-{dy:02d}, "
                f"lat={lat:.4f}N, lon={lon:.4f}E, region=South China Sea\n"
            )
            out.write("depth_m,temp_C,salinity_PSU,sound_speed_ms\n")
            for zv, Tv, Sv, cv in zip(z_arr, T_arr, S_arr, c_arr):
                out.write(f"{zv:.2f},{Tv:.4f},{Sv:.4f},{cv:.4f}\n")
        return z_arr, c_arr

    raise KeyError(f"WOD cast {uid} not found in {wod_path}")


_Z_SCS_MAIN, _C_SCS_MAIN = load_scs_ctd_cast(SCS_MAIN_UID)
_Z_SCS_ALT, _C_SCS_ALT = load_scs_ctd_cast(SCS_ALT_UID)


def profile_iso(z):
    return np.full_like(np.asarray(z, float), 1500.0)


def profile_scs_ctd(z):
    """中国南海实测 CTD 剖面（WOD Cast 10461116，Mackenzie 公式换算）：
    10 m 处 1540.95 m/s，950 m 处 1482.93 m/s，声道轴 1040.0 m（1482.50 m/s）。"""
    z = np.asarray(z, float)
    return np.interp(z, _Z_SCS_MAIN, _C_SCS_MAIN)


def profile_scs_smooth(z):
    """对南海实测 CTD 剖面作 60 m 滑动平均（滤除米级细结构，模拟历史平滑剖面）。"""
    z_grid = np.arange(0.0, 1201.0, 1.0)
    c_raw = np.interp(z_grid, _Z_SCS_MAIN, _C_SCS_MAIN)
    win = 60
    pad_l = win // 2
    pad_r = win - 1 - pad_l
    c_pad = np.pad(c_raw, (pad_l, pad_r), mode="edge")
    c_smooth = np.convolve(c_pad, np.ones(win) / win, mode="valid")
    return np.interp(np.asarray(z, float), z_grid, c_smooth)


def profile_scs_alt(z):
    """同海域另一实测 CTD 站位（WOD Cast 10458865，1998-04，19.01°N, 117.00°E）。"""
    z = np.asarray(z, float)
    return np.interp(z, _Z_SCS_ALT, _C_SCS_ALT)


def profile_munk_ref(z):
    """大洋 Munk 经验剖面（声道轴 1300 m 处 1500 m/s，仅作跨海域失配参照）。"""
    z = np.asarray(z, float)
    zeta = 2.0 * (z - 1300.0) / 1300.0
    return 1500.0 * (1.0 + 0.00737 * (zeta - 1.0 + np.exp(-zeta)))


def profile_thermocline(z):
    """强跃层参照剖面：表层约 1530 m/s，300 m 处降至 1482 m/s，其下缓慢回升。"""
    z = np.asarray(z, float)
    upper = 1530.0 - 48.0 * np.tanh(z / 120.0) / np.tanh(2.5)
    lower = 1482.0 + 0.012 * (z - 300.0)
    return np.where(z <= 300.0, upper, lower)


def profile_positive(z):
    """正梯度剖面：声速随深度递增，声线持续朝上弯曲（无转向点）。"""
    z = np.asarray(z, float)
    return 1494.0 + 0.046 * (z - 10.0)


def profile_negative(z):
    """负梯度剖面：声速随深度递减，声线持续朝下弯曲（无转向点）。"""
    z = np.asarray(z, float)
    return 1541.0 - 0.031 * (z - 10.0)


def profile_channel(z):
    """深海声道（SOFAR）：声速极小值轴位于 400 m，轴两侧声速分别递减、递增；
    声线越过声道轴后由下弯转为上弯，向轴面汇聚，形成声道约束。"""
    z = np.asarray(z, float)
    upper = 1530.0 - 0.1125 * z               # 10 m: 1528.9 → 400 m: 1485.0
    lower = 1485.0 + 0.0200 * (z - 400.0)     # 400 m: 1485.0 → 950 m: 1496.0
    return np.where(z <= 400.0, upper, lower)


PROFILES = {
    "iso": ("常声速", profile_iso),
    "scs": ("南海实测 CTD", profile_scs_ctd),
    "thermo": ("强跃层参照", profile_thermocline),
}

# 三类典型剖面：用于声线轨迹与收敛性验证（X.4.1）
TYPICAL_PROFILES = {
    "pos": ("正梯度", profile_positive),
    "neg": ("负梯度", profile_negative),
    "chan": ("深海声道", profile_channel),
}

# --------------------------------------------------------------------------
# 分层正演：式 (4-13)(4-14)，零梯度按式 (4-15)
# --------------------------------------------------------------------------
def discretize(profile, z_top, z_bot, dz=1.0):
    d = np.arange(z_top, z_bot + 0.5 * dz, dz)
    if d[-1] < z_bot - 1e-9:
        d = np.append(d, z_bot)
    return d, profile(d)


def forward(theta0, d, s):
    """返回水平距离 H 与单程传播时间 T；theta0 支持一维数组。"""
    theta0 = np.atleast_1d(np.asarray(theta0, float))
    p = np.cos(theta0) / s[0]

    dd = np.diff(d)
    g = np.diff(s) / dd
    s_prev, s_next = s[:-1], s[1:]

    q = np.sqrt(np.maximum(1.0 - (p[:, None] * s_next[None, :]) ** 2, 0.0))
    q_prev = np.sqrt(np.maximum(1.0 - (p[:, None] * s_prev[None, :]) ** 2, 0.0))

    lin = np.abs(g) > 1e-12
    gl = np.where(lin, g, 1.0)

    with np.errstate(divide="ignore", invalid="ignore"):
        dh_lin = (q_prev - q) / (p[:, None] * gl[None, :])
        dt_lin = np.log((s_next[None, :] / s_prev[None, :]) * (1.0 + q_prev) / (1.0 + q)) / gl[None, :]

    q_prev_safe = np.where(q_prev > 1e-12, q_prev, 1.0)
    dh_zero = dd[None, :] * (p[:, None] * s_prev[None, :]) / q_prev_safe
    dt_zero = dd[None, :] / (s_prev[None, :] * q_prev_safe)

    dh = np.where(lin[None, :], dh_lin, dh_zero)
    dt = np.where(lin[None, :], dt_lin, dt_zero)
    return dh.sum(axis=1), dt.sum(axis=1)


def theta_range(d, s):
    """可搜索掠射角区间下界，式 (4-16)。"""
    theta_c = np.arccos(min(1.0, s[0] / s.max()))
    return max(theta_c, 1e-6), np.pi / 2.0 - 1e-6


def bisect(tau_target, d, s, eps_t=1e-6, jmax=80):
    """式 (4-18)：由单程时延反解初始掠射角，返回角度与残差历史。"""
    tau = np.atleast_1d(np.asarray(tau_target, float))
    tc, tu = theta_range(d, s)
    lo = np.full(tau.shape, tc)
    hi = np.full(tau.shape, tu)
    hist = []
    for _ in range(jmax):
        mid = 0.5 * (lo + hi)
        _, T = forward(mid, d, s)
        e = T - tau
        hist.append(np.abs(e).max())
        lo = np.where(e > 0, mid, lo)
        hi = np.where(e > 0, hi, mid)
        if np.all(np.abs(e) < eps_t):
            break
    mid = 0.5 * (lo + hi)
    _, T = forward(mid, d, s)
    return mid, T - tau, np.array(hist)


def invert_range(tau, za, zb, d, s, **kw):
    """式 (4-20)：由单程时延反演斜距。"""
    theta, resid, hist = bisect(tau, d, s, **kw)
    H, _ = forward(theta, d, s)
    return np.sqrt(H ** 2 + (zb - za) ** 2), theta, resid, hist


def invert_horizontal(tau, za, zb, d, s, **kw):
    """由单程时延反演水平距离（X.4 基线对比按水平距离口径）。

    与 invert_range 共用同一套二分反演，只把输出由勾股合成斜距改为直接
    取水平位移，使基线误差可直接在任务关心的水平距离上比较。
    """
    theta, resid, hist = bisect(tau, d, s, **kw)
    H, _ = forward(theta, d, s)
    return H, theta, resid, hist


def tau_of_horizontal(H_target, za, zb, d, s):
    """给定真实水平距离，反算对应的单程时延。

    先在 H 上解出精确角度（H 关于 theta 单调递减），再前推得 T，
    避免在时延网格上插值引入的不一致（插值误差可达厘米量级，
    会掩盖剖面简化本身的毫米级偏差）。
    """
    tc, tu = theta_range(d, s)
    lo, hi = tc, tu
    for _ in range(80):
        mid = 0.5 * (lo + hi)
        H, _ = forward(mid, d, s)
        if H[0] > H_target:
            lo = mid
        else:
            hi = mid
    theta = 0.5 * (lo + hi)
    _, T = forward(theta, d, s)
    return float(T[0])


def tau_of_range(R, za, zb, d, s):
    """给定真实斜距，反算对应的单程时延（按几何关系折算为水平距离后求解）。"""
    return tau_of_horizontal(np.sqrt(R ** 2 - (zb - za) ** 2), za, zb, d, s)


def equivalent_speed(profile, za, zb, dz=0.5):
    """等效声速：c_e = Δz / ∫dz/c（沿深度的调和平均）。"""
    z = np.arange(za, zb, dz)
    integ = np.trapezoid(1.0 / profile(z), z) if hasattr(np, "trapezoid") else np.trapz(1.0 / profile(z), z)
    return (zb - za) / integ


# --------------------------------------------------------------------------
# DM-EICPS 剖面简化
# --------------------------------------------------------------------------
def dm_eicps(d, s, n_target):
    """最大距离缩减准则的等间隔控制点搜索。"""
    keep = [0, len(d) - 1]
    while len(keep) < n_target:
        idx = np.array(sorted(keep))
        dev = np.abs(s - np.interp(d, d[idx], s[idx]))
        mask = np.ones(len(d), bool)
        mask[idx] = False
        if not mask.any():
            break
        keep.append(int(np.argmax(np.where(mask, dev, -np.inf))))
    idx = np.array(sorted(set(keep)))
    return d[idx], s[idx]


# 剖面简化偏差的统一口径：在 0.1–1.0 km 水平距离上取 RMS，用于图 4.7(b)、
# 表 4.2 与实时性折中图，三处引用同一组数值，避免口径不一致。
SVP_PROBE_H = np.linspace(100.0, 1000.0, 18)


def svp_bias_curve(is_list, z_top=10.0, z_bot=950.0, h_probe=SVP_PROBE_H):
    """剖面简化引起的水平距离偏差 RMS 随特征点数 $I_s$ 的变化。

    以原始全分层剖面在同一时延下的反演结果为基准逐点作差，再对探测距离取
    均方根；这样得到的偏差只反映简化本身，不含声速模型失配的影响。
    """
    d, s = discretize(profile_scs_ctd, z_top, z_bot, 1.0)
    tau = [tau_of_horizontal(Hp, z_top, z_bot, d, s) for Hp in h_probe]
    ref = [invert_horizontal(t, z_top, z_bot, d, s)[0][0] for t in tau]
    out = {}
    for Is in np.atleast_1d(is_list):
        dsi, ssi = dm_eicps(d, s, int(Is))
        errs = [invert_horizontal(t, z_top, z_bot, dsi, ssi)[0][0] - r
                for t, r in zip(tau, ref)]
        out[float(Is)] = float(np.sqrt(np.mean(np.square(errs))))
    return out


# --------------------------------------------------------------------------
# 图：声速剖面与简化折线
# --------------------------------------------------------------------------
def fig_svp(z_top=10.0, z_bot=950.0, H=800.0):
    """剖面简化的几何形态与距离偏差，合并为双栏图 (a)(b)。"""
    d, s = discretize(profile_scs_ctd, z_top, z_bot, 1.0)
    ds, ss = dm_eicps(d, s, IS_ADOPT)
    ds2, ss2 = dm_eicps(d, s, 60)

    is_list = np.array([6, 8, 10, 12, 16, 20, 30, 40, 60, 80, 120], float)
    curve = svp_bias_curve(is_list, z_top, z_bot)
    bias = np.array([curve[float(k)] for k in is_list])

    fig, (ax, ax2) = plt.subplots(
        1, 2, figsize=(6.4, 3.9), gridspec_kw={"width_ratios": [1.0, 1.0]}
    )

    ax.plot(s, d, "-", lw=0.8, color="0.62", label="原始（$I=940$）")
    ax.plot(ss2, ds2, "-", lw=1.1, color="#1f6f8b", label="简化（$I_s=60$）")
    ax.plot(ss, ds, "o-", ms=1.8, lw=0.9, color="#c0392b", label="简化（$I_s=%d$）" % IS_ADOPT)
    ax.invert_yaxis()
    ax.set_xlabel("声速 $s$ / (m·s$^{-1}$)")
    ax.set_ylabel("深度 $z$ / m")
    ax.grid(alpha=0.25, lw=0.4)
    ax.legend(loc="upper left", fontsize=6.4, frameon=True,
              facecolor="white", framealpha=0.90, edgecolor="none")
    ax.set_xlim(1480, 1545)
    ax.text(0.5, -0.18, "(a) 剖面简化对比", transform=ax.transAxes, ha="center", va="top", fontsize=9.5)

    inset = ax.inset_axes([0.46, 0.12, 0.48, 0.36])
    lo, hi = 150.0, 320.0
    m = (d >= lo) & (d <= hi)
    inset.plot(s[m], d[m], "-", lw=0.8, color="0.62")
    m2 = (ds2 >= lo) & (ds2 <= hi)
    inset.plot(ss2[m2], ds2[m2], "-", lw=1.0, color="#1f6f8b")
    m3 = (ds >= lo) & (ds <= hi)
    inset.plot(ss[m3], ds[m3], "o-", ms=1.5, lw=0.8, color="#c0392b")
    inset.invert_yaxis()
    inset.set_xticks([1494, 1500, 1506])
    inset.tick_params(labelsize=4.8, length=1.6, pad=1)
    inset.grid(alpha=0.3, lw=0.3)

    ax2.plot(is_list, bias, "o-", ms=3.0, lw=1.0, color="#c0392b")
    ax2.set_xscale("log")
    ax2.set_yscale("log")
    sci_axis(ax2, "x")
    sci_axis(ax2, "y")
    ax2.set_xlabel("简化特征点数 $I_s$")
    ax2.set_ylabel("水平距离偏差 RMS / m")
    ax2.grid(alpha=0.25, lw=0.4, which="both")
    ax2.text(0.5, -0.18, "(b) 简化距离偏差", transform=ax2.transAxes, ha="center", va="top", fontsize=9.5)

    fig.tight_layout()
    fig.savefig(os.path.join(FIGDIR, "sim_svp.pdf"))
    plt.close(fig)
    return dict(zip(is_list.tolist(), np.round(bias, 4).tolist()))


# --------------------------------------------------------------------------
# 图：单调性验证
# --------------------------------------------------------------------------
def fig_monotone(za=10.0, zb=950.0):
    fig, axes = plt.subplots(1, 2, figsize=(6.2, 2.8))
    colors = {"iso": "0.55", "scs": "#c0392b", "thermo": "#1f6f8b"}
    styles = {"iso": "-", "scs": "-", "thermo": "--"}
    for key, (label, prof) in PROFILES.items():
        d, s = discretize(prof, za, zb, 2.0)
        tc, _ = theta_range(d, s)
        # theta0 -> 0 表示近垂直出射，H 发散，绘图从 3° 起
        th = np.linspace(max(tc, np.radians(3.0)), np.radians(88.0), 240)
        H, T = forward(th, d, s)
        axes[0].plot(np.degrees(th), T * 1e3, styles[key], color=colors[key], lw=1.1, label=label)
        axes[1].plot(np.degrees(th), H / 1e3, styles[key], color=colors[key], lw=1.1)
    axes[0].set_ylabel("单程传播时间 $T$ / ms")
    axes[1].set_ylabel("水平距离 $H$ / km")
    axes[0].set_ylim(0, 4000)
    axes[1].set_ylim(0, 6)
    for ax in axes:
        ax.set_xlabel("初始掠射角 $\\theta_0$ / (°)")
        ax.set_xlim(0, 90)
        ax.grid(alpha=0.25, lw=0.4)
    axes[0].legend(fontsize=7.5, loc="upper right")
    axes[0].text(0.5, -0.28, "(a) 单程传播时间", transform=axes[0].transAxes, ha="center", va="top", fontsize=9.5)
    axes[1].text(0.5, -0.28, "(b) 水平距离", transform=axes[1].transAxes, ha="center", va="top", fontsize=9.5)
    fig.tight_layout()
    fig.savefig(os.path.join(FIGDIR, "sim_monotone.pdf"))
    plt.close(fig)


# --------------------------------------------------------------------------
# 图：二分收敛
# --------------------------------------------------------------------------
def fig_bisect(za=10.0, zb=950.0, R=2000.0):
    d, s = discretize(profile_scs_ctd, za, zb, 1.0)
    tau = tau_of_range(R, za, zb, d, s)
    _, theta_opt, _, hist = invert_range(tau, za, zb, d, s)

    fig, ax = plt.subplots(figsize=(3.4, 2.8))
    j = np.arange(1, len(hist) + 1)
    ax.semilogy(j, hist * 1e6, "o-", ms=3, lw=0.9, color="#1f6f8b")
    ax.set_xlabel("迭代次数 $j$")
    ax.set_ylabel("时间残差 $|e|$ / μs")
    sci_axis(ax, "y")
    ax.grid(alpha=0.25, lw=0.4, which="both")
    ax.set_xlim(0, len(hist) + 1)
    fig.tight_layout()
    fig.savefig(os.path.join(FIGDIR, "sim_bisect.pdf"))
    plt.close(fig)
    return len(hist), float(np.degrees(theta_opt[0]))


# --------------------------------------------------------------------------
# 基线误差（水平距离口径，X.4.2）
# --------------------------------------------------------------------------
CONFIG = dict(
    za=10.0,
    zb=950.0,
    H_list=np.arange(100.0, 2001.0, 100.0),   # 真实水平距离 0.1–2.0 km，覆盖至设计作用距离
    n_mc=400,
    sigma_t=20e-6,
    p_late=0.06,
    seed=2024,
)


def _to_horizontal(R_est, dz):
    """把单一等效声速类模型给出的声程估计折算为水平距离。

    常声速与等效声速模型输出的是声程 $c\\,\\tau$，要与本文方法的水平距离
    输出同口径比较，须按勾股关系折算。当声程估计小于深度差时无实数解，
    置为 NaN 并按“不可解”统计，不强行截断。
    """
    R_est = np.asarray(R_est, float)
    radicand = R_est ** 2 - dz ** 2
    return np.where(radicand > 0.0, np.sqrt(np.maximum(radicand, 0.0)), np.nan)


def run_baselines(cfg=CONFIG):
    rng = np.random.default_rng(cfg["seed"])
    za, zb = cfg["za"], cfg["zb"]
    dz = zb - za
    d_full, s_full = discretize(profile_scs_ctd, za, zb, 1.0)
    d_simp, s_simp = dm_eicps(d_full, s_full, IS_ADOPT)
    c_eq = equivalent_speed(profile_scs_ctd, za, zb)
    c0 = 1500.0

    res = {k: [] for k in ("B0", "B1", "B2", "B3")}
    for H in cfg["H_list"]:
        tau = tau_of_horizontal(H, za, zb, d_full, s_full)
        noise = rng.normal(0.0, cfg["sigma_t"], cfg["n_mc"])
        late = rng.random(cfg["n_mc"]) < cfg["p_late"]
        noise[late] += 3.0 * cfg["sigma_t"]      # 漏检首达径 → 时延偏大
        tau_m = tau + noise

        res["B0"].append(_to_horizontal(c0 * tau_m, dz))
        res["B1"].append(_to_horizontal(c_eq * tau_m, dz))
        res["B2"].append(invert_horizontal(tau_m, za, zb, d_simp, s_simp)[0])
        res["B3"].append(invert_horizontal(tau_m, za, zb, d_full, s_full)[0])

    return {k: np.array(v) for k, v in res.items()}, c_eq


def fig_baselines(res, cfg=CONFIG):
    H_list = cfg["H_list"]
    spec = [
        ("B0", "B0 常声速模型", "0.5", "-"),
        ("B1", "B1 等效声速修正", "#1f6f8b", "--"),
        ("B2", "B2 简化剖面 + 二分（本文）", "#c0392b", "-"),
        ("B3", "B3 全分层 + 二分", "0.15", ":"),
    ]
    fig, axes = plt.subplots(1, 2, figsize=(6.3, 2.8))
    for key, lab, col, ls in spec:
        err = res[key] - H_list[:, None]
        rmse = np.sqrt(np.nanmean(err ** 2, axis=1))
        rel = 100.0 * np.sqrt(np.nanmean((err / H_list[:, None]) ** 2, axis=1))
        axes[0].plot(H_list, rmse, ls, color=col, lw=1.1, label=lab)
        axes[1].plot(H_list, rel, ls, color=col, lw=1.1)
    axes[0].set_ylabel("水平距离 RMSE / m")
    axes[1].set_ylabel("相对误差 / %")
    for ax in axes:
        ax.set_xlabel("真实水平距离 $H$ / m")
        ax.set_yscale("log")
        sci_axis(ax, "y")
        ax.grid(alpha=0.25, lw=0.4, which="both")
    axes[0].legend(fontsize=7, loc="upper left")
    axes[0].text(0.5, -0.25, "(a) 水平距离均方根误差", transform=axes[0].transAxes, ha="center", va="top", fontsize=9.5)
    axes[1].text(0.5, -0.25, "(b) 相对误差", transform=axes[1].transAxes, ha="center", va="top", fontsize=9.5)
    fig.tight_layout()
    fig.savefig(os.path.join(FIGDIR, "sim_baselines.pdf"))
    plt.close(fig)

    report = {}
    for key, *_ in spec:
        err = res[key] - H_list[:, None]
        per_pt = np.sqrt(np.nanmean(err ** 2, axis=1))
        rel_pt = 100.0 * np.sqrt(np.nanmean((err / H_list[:, None]) ** 2, axis=1))
        valid = ~np.isnan(err)
        report[key] = dict(
            rmse=float(np.sqrt(np.nanmean(err ** 2))) if valid.any() else float("nan"),
            rmse_max=float(np.nanmax(per_pt)) if np.isfinite(per_pt).any() else float("nan"),
            rel_max=float(np.nanmax(rel_pt)) if np.isfinite(rel_pt).any() else float("nan"),
            bias=float(np.nanmean(err)) if valid.any() else float("nan"),
            maxabs=float(np.nanmax(np.abs(err))) if valid.any() else float("nan"),
            unsolvable=int(np.count_nonzero(np.isnan(res[key]))),
        )
    return report


# --------------------------------------------------------------------------
# 图：深度区间宽度
# --------------------------------------------------------------------------
def fig_depth_interval(za=10.0, zb=950.0, R=2000.0, dz_step=1.0):
    """深度不确定度引起的区间。对单应答器测距，时延固定时斜距 R 几乎不随
    z_b 变化（声线弧长近似守恒，几何与声线弯曲相互抵消），真正敏感的是水平
    距离 H，故两种区间同图给出。每次按新的 z_b 重新离散，因为 z_b 改变会同时
    改变累加层数与最后一层的截断位置。"""
    d0, s0 = discretize(profile_scs_ctd, za, zb, dz_step)
    tau = tau_of_range(R, za, zb, d0, s0)

    dz_list = np.array([0, 1, 2, 3, 5, 8, 10, 15, 20, 30], float)
    wR, wH = [], []
    for dz in dz_list:
        vals_R, vals_H = [], []
        for z in (zb - dz, zb + dz):
            d, s = discretize(profile_scs_ctd, za, z, dz_step)
            theta = bisect(tau, d, s)[0]
            H, _ = forward(theta, d, s)
            vals_H.append(float(H[0]))
            vals_R.append(float(np.sqrt(H[0] ** 2 + (z - za) ** 2)))
        wR.append(abs(vals_R[1] - vals_R[0]))
        wH.append(abs(vals_H[1] - vals_H[0]))

    fig, ax = plt.subplots(figsize=(3.5, 2.9))
    ax.plot(dz_list, wH, "o-", ms=3.4, lw=1.0, color="#c0392b",
            label="水平距离区间 $H_{\\max}-H_{\\min}$")
    ax.plot(dz_list, wR, "s--", ms=3.0, lw=1.0, color="#1f6f8b",
            label="斜距区间 $R_{\\max}-R_{\\min}$")
    ax.set_xlabel("深度不确定度 $\\delta z_b$ / m")
    ax.set_ylabel("区间宽度 / m")
    ax.grid(alpha=0.25, lw=0.4)
    ax.legend(fontsize=7.5, loc="upper left")
    fig.tight_layout()
    fig.savefig(os.path.join(FIGDIR, "sim_depth_interval.pdf"))
    plt.close(fig)
    return {
        "dz": dz_list.tolist(),
        "width_H": np.round(wH, 3).tolist(),
        "width_R": np.round(wR, 3).tolist(),
    }


# --------------------------------------------------------------------------
# 图：剖面简化的偏差与运算量
# --------------------------------------------------------------------------
def fig_svp_tradeoff(z_top=10.0, z_bot=950.0, H=800.0):
    """表 4.2 用的数据（与 fig_svp 的 (b) 栏同一口径）。"""
    is_list = np.array([6, 8, 10, 12, 16, 20, 30, 40, 60, 80, 120], float)
    curve = svp_bias_curve(is_list, z_top, z_bot)
    return {k: round(v, 4) for k, v in curve.items()}


def ray_path(theta0, d, s, n_per_layer=24):
    """沿分层剖面追踪声线，返回每一层的 (x, z) 折线。

    与 forward() 共用同一套解析式：第 i 层内 dh_i = (q_{i-1}-q_i)/(p g_i)，
    故按层累加的水平位移与 forward() 的 H 逐点相同（实测差 <1e-11 m）。
    该函数只用于绘图，不参与反演，故按层细分采样以得到光滑圆弧。
    """
    th = np.atleast_1d(np.asarray(theta0, float))
    p = np.cos(th) / s[0]
    out = []
    for pk in p:
        xs, zs = [0.0], [float(d[0])]
        for i in range(len(d) - 1):
            g = (s[i + 1] - s[i]) / (d[i + 1] - d[i])
            zz = np.linspace(d[i], d[i + 1], n_per_layer)
            q0 = np.sqrt(max(1.0 - (pk * s[i]) ** 2, 0.0))
            if abs(g) > 1e-12:
                ss = s[i] + g * (zz - d[i])
                qq = np.sqrt(np.maximum(1.0 - (pk * ss) ** 2, 0.0))
                xx = xs[-1] + (q0 - qq) / (pk * g)
            else:
                xx = xs[-1] + (zz - d[i]) * pk * s[i] / q0
            xs.extend(xx[1:].tolist())
            zs.extend(zz[1:].tolist())
        out.append((np.array(xs), np.array(zs)))
    return out


def fig_ray_paths(za=10.0, zb=950.0, R=2000.0, depth=1000.0, dz=1.0):
    """声线追踪：传播路径族、反演解路径，以及声线弯曲相对直线弦的偏离量。

    (a) 全水深视图。声源位于 z_a，声线按初始掠射角排开，海底按深度填充。
    (b) 反演解路径与同深度差的直线弦对比。剖面弯曲量很小，在全水深图上
        不可分辨，故单列此栏量化。
    """
    d_deep, s_deep = discretize(profile_scs_ctd, za, depth, dz)
    d, s = discretize(profile_scs_ctd, za, zb, dz)
    tau = tau_of_range(R, za, zb, d, s)
    theta_sol = float(bisect(tau, d, s)[0][0])
    H_sol, _ = forward(theta_sol, d, s)

    fig, axes = plt.subplots(1, 2, figsize=(7.0, 3.6),
                             gridspec_kw={"width_ratios": [1.15, 1.0]})

    # ---- (a) 全水深路径族 -----------------------------------------------
    ax = axes[0]
    th_deg = np.array([4.0, 5.0, 6.5, 8.0, 10.5, 13.0, 16.0, 20.0, 25.0, 31.0])
    cmap = plt.get_cmap("viridis")
    for k, deg in enumerate(th_deg):
        xs, zs = ray_path(np.radians(deg), d_deep, s_deep)[0]
        ax.plot(xs / 1e3, zs, "-", lw=0.85,
                color=cmap(0.05 + 0.85 * k / (len(th_deg) - 1)), zorder=2)

    # 海底
    ax.fill_between([-0.2, 6.2], depth, depth + 90, color="#d8b4a0",
                    alpha=0.85, lw=0, zorder=3)
    ax.plot([-0.2, 6.2], [depth, depth], "-", lw=0.9, color="#8c5a45", zorder=4)

    # 反演解：以 2 km 斜距的解路径强调
    xs, zs = ray_path(theta_sol, d, s)[0]
    ax.plot(xs / 1e3, zs, "-", lw=1.7, color="#c0392b", zorder=5,
            label="反演解（$R=2$ km）")
    ax.plot(0.0, za, "*", ms=12, color="#c0392b", zorder=6, label="声源 $z_a$")
    ax.plot(H_sol[0] / 1e3, zb, "o", ms=7, mfc="white", mew=1.4,
            color="#1f3864", zorder=6, label="接收器 $z_b$")

    ax.set_xlabel("水平距离 $x$ / km")
    ax.set_ylabel("深度 $z$ / m")
    ax.invert_yaxis()
    ax.set_xlim(-0.2, 6.2)
    ax.set_ylim(depth + 120, za - 20)
    ax.grid(alpha=0.22, lw=0.4)
    ax.legend(fontsize=7.0, loc="upper right", handlelength=1.6,
              borderpad=0.25, labelspacing=0.25, framealpha=0.92)
    ax.text(5.95, depth - 22, "海底", ha="right", va="bottom", fontsize=7.4,
            color="#8c5a45")
    ax.annotate("掠射角增大", xy=(1.3, 760), xytext=(2.9, 700), fontsize=7.6,
                color="0.25", arrowprops=dict(arrowstyle="->", lw=0.6, color="0.45"))
    ax.text(0.5, -0.21, "(a) 全水深声线簇", transform=ax.transAxes, ha="center", va="top", fontsize=9.5)

    # ---- (b) 弯曲量：与直线弦的偏离 -------------------------------------
    ax = axes[1]
    spec = [(1000.0, "#1f6f8b", "--"), (1500.0, "#c0392b", "-"),
            (2000.0, "#d68910", "-.")]
    max_dev = 0.0
    for Rk, col, ls in spec:
        tk = tau_of_range(Rk, za, zb, d, s)
        th = float(bisect(tk, d, s)[0][0])
        xs, zs = ray_path(th, d, s)[0]
        Hk = xs[-1]
        chord = (zs - za) / (zb - za) * Hk          # 同深度差下的直线弦
        dev = (xs - chord)                             # 声线相对弦线的前伸量
        max_dev = max(max_dev, np.abs(dev).max())
        ax.plot(dev, zs, ls, lw=1.15, color=col,
                label="$R=%.1f$ km（$H=%.2f$ km）" % (Rk / 1e3, Hk / 1e3))
        ax.plot(dev[np.argmax(np.abs(dev))], zs[np.argmax(np.abs(dev))], "o",
                ms=3.6, color=col)

    ax.axvline(0, lw=0.7, color="0.45")
    ax.set_xlabel("相对直线弦的前伸量 $\\Delta x$ / m")
    ax.set_ylabel("深度 $z$ / m")
    ax.invert_yaxis()
    ax.set_ylim(zb + 40, za - 20)
    ax.grid(alpha=0.25, lw=0.4)
    ax.legend(fontsize=7.0, loc="lower right", handlelength=2.0,
              borderpad=0.25, labelspacing=0.3)
    ax.text(0.5, -0.21, "(b) 相对直线弦前伸量", transform=ax.transAxes, ha="center", va="top", fontsize=9.5)
    ax.annotate("声线比直线弦长\n（按弧线传播）", xy=(21.5, 195),
                xytext=(6.2, 540), fontsize=7.0, color="0.3",
                arrowprops=dict(arrowstyle="->", lw=0.55, color="0.5"))

    fig.tight_layout(w_pad=1.3)
    fig.savefig(os.path.join(FIGDIR, "sim_ray_paths.pdf"))
    plt.close(fig)
    return dict(theta_sol=float(np.degrees(theta_sol)), H_sol=float(H_sol[0]),
                tau_sol=float(tau), max_dev=float(max_dev))


# --------------------------------------------------------------------------
# 典型剖面下的声线轨迹与收敛性验证（X.4.1）
# --------------------------------------------------------------------------
def fig_typical_profiles(za=10.0, zb=950.0, H=2000.0):
    """正梯度、负梯度与深海声道三类典型剖面下的声速结构与声线弯曲。

    三类剖面都由 Snell 定律决定弯曲方向，区别在于声速结构：正、负梯度剖面
    在 z_a 至 z_b 内单调，声线持续单向弯曲；深海声道剖面的声速极小值轴落在
    区间内，声线在轴两侧的弯曲方向相反，向轴面汇聚。
    """
    fig, axes = plt.subplots(1, 2, figsize=(6.8, 3.0),
                             gridspec_kw={"width_ratios": [1.0, 1.0]})
    colors = {"pos": "#c0392b", "neg": "#1f6f8b", "chan": "#d68910"}
    report = {}

    # (a) 三类剖面的声速结构
    ax = axes[0]
    for key, (label, prof) in TYPICAL_PROFILES.items():
        d, s = discretize(prof, za, zb, 1.0)
        ax.plot(s, d, "-", lw=1.2, color=colors[key], label=label)
    ax.invert_yaxis()
    ax.set_xlabel("声速 $s$ / (m·s$^{-1}$)")
    ax.set_ylabel("深度 $z$ / m")
    ax.grid(alpha=0.25, lw=0.4)
    ax.legend(fontsize=7, loc="lower right")
    ax.text(0.5, -0.25, "(a) 三类典型声速剖面", transform=ax.transAxes, ha="center", va="top", fontsize=9.5)

    # (b) 相对直线弦的前伸量：弯曲量的可视形态
    ax = axes[1]
    for key, (label, prof) in TYPICAL_PROFILES.items():
        d, s = discretize(prof, za, zb, 1.0)
        tau = tau_of_horizontal(H, za, zb, d, s)
        theta_sol = float(bisect(tau, d, s)[0][0])
        xs, zs = ray_path(theta_sol, d, s)[0]
        chord = (zs - za) / (zb - za) * xs[-1]
        dev = xs - chord
        ax.plot(dev, zs, "-", lw=1.2, color=colors[key],
                label="%s（$\\theta_0=%.1f^\\circ$）" % (label, np.degrees(theta_sol)))
        imax = int(np.argmax(np.abs(dev)))
        ax.plot(dev[imax], zs[imax], "o", ms=3.6, color=colors[key])
        report[key] = dict(theta=float(np.degrees(theta_sol)), H=float(xs[-1]),
                           dev_max=float(np.abs(dev).max()))
    ax.axvline(0, lw=0.7, color="0.45")
    ax.invert_yaxis()
    ax.set_xlabel("相对直线弦的前伸量 $\\Delta x$ / m")
    ax.set_ylabel("深度 $z$ / m")
    ax.grid(alpha=0.25, lw=0.4)
    ax.legend(fontsize=6.4, loc="lower right", frameon=True,
              facecolor="white", framealpha=0.88, edgecolor="none")
    ax.text(0.5, -0.25, "(b) 声线相对直线弦前伸量", transform=ax.transAxes, ha="center", va="top", fontsize=9.5)

    fig.tight_layout(w_pad=1.2)
    fig.savefig(os.path.join(FIGDIR, "sim_typical_profiles.pdf"))
    plt.close(fig)
    return report


def fig_convergence(za=10.0, zb=950.0, H=2000.0):
    """三类典型剖面下的二分残差收敛过程（X.4.1）。

    三类剖面的可解区间与时延灵敏度不同，故所需迭代次数略有差别，但都
    落在对数级估计之内，说明二分搜索对剖面结构不敏感。
    """
    fig, axes = plt.subplots(1, 2, figsize=(6.4, 2.8))
    report = {}
    colors = {"pos": "#c0392b", "neg": "#1f6f8b", "chan": "#d68910"}
    for key, (label, prof) in TYPICAL_PROFILES.items():
        d, s = discretize(prof, za, zb, 1.0)
        tau = tau_of_horizontal(H, za, zb, d, s)
        _, theta_opt, _, hist = invert_range(tau, za, zb, d, s)
        j = np.arange(1, len(hist) + 1)
        axes[0].semilogy(j, hist * 1e6, "o-", ms=2.6, lw=1.0,
                         color=colors[key], label=label)
        tc, _ = theta_range(d, s)
        eps_t = 1e-6
        h = 1e-4
        dT = (forward(theta_opt[0] + h, d, s)[1][0]
              - forward(theta_opt[0] - h, d, s)[1][0]) / (2 * h)
        n_angle = (np.pi / 2.0 - tc) / (eps_t / abs(dT))
        report[key] = dict(j=int(len(hist)),
                           theta=float(np.degrees(theta_opt[0])),
                           dTdth=float(abs(dT)),
                           n_angle=float(n_angle))
    axes[0].set_xlabel("迭代次数 $j$")
    axes[0].set_ylabel("时间残差 $|e|$ / μs")
    sci_axis(axes[0], "y")
    axes[0].grid(alpha=0.25, lw=0.4, which="both")
    axes[0].legend(fontsize=7, loc="upper right")
    axes[0].text(0.5, -0.28, "(a) 二分残差收敛曲线", transform=axes[0].transAxes, ha="center", va="top", fontsize=9.5)

    keys = list(TYPICAL_PROFILES)
    x = np.arange(len(keys))
    jj = [report[k]["j"] for k in keys]
    lg = [np.log2(report[k]["n_angle"]) for k in keys]
    axes[1].bar(x - 0.19, jj, width=0.36, color="#c0392b", label="二分迭代次数")
    axes[1].bar(x + 0.19, lg, width=0.36, color="#1f6f8b",
                label="遍历次数对数值 $\\log_2 N$")
    axes[1].set_xticks(x)
    axes[1].set_xticklabels([TYPICAL_PROFILES[k][0] for k in keys], fontsize=7)
    axes[1].set_ylabel("搜索次数")
    axes[1].set_ylim(0, max(lg) * 1.35)
    axes[1].grid(alpha=0.25, lw=0.4, axis="y")
    axes[1].legend(fontsize=6.6, loc="upper left")
    axes[1].text(0.5, -0.28, "(b) 搜索次数对比", transform=axes[1].transAxes, ha="center", va="top", fontsize=9.5)
    fig.tight_layout()
    fig.savefig(os.path.join(FIGDIR, "sim_convergence.pdf"))
    plt.close(fig)
    return report


# --------------------------------------------------------------------------
# 甲板端单次解算实时性与算力折中（X.4.3）
# --------------------------------------------------------------------------
def run_realtime(za=10.0, zb=950.0, H=800.0, n_rep=40):
    """测量甲板端单次解算的耗时与逐层运算量随剖面简化点数的变化。

    耗时以本机 Python 实现为准，取多次重复的最小值，以尽量剔除解释器与
    调度抖动；它只用于说明算法层面的量级关系与随 $I_s$ 的趋势，目标嵌入式
    平台的绝对耗时须由第 5 章实测给出。逐层运算次数 $I_s\\cdot j$ 与平台
    无关，可直接用于换算，故两者同图给出。
    """
    d_full, s_full = discretize(profile_scs_ctd, za, zb, 1.0)
    Is_list = np.array([6, 8, 10, 12, 16, 20, 30, 40, 60, 80, 120, 940], float)
    H_probe = np.linspace(100.0, 1000.0, 10)
    tau_ref = [tau_of_horizontal(Hp, za, zb, d_full, s_full) for Hp in H_probe]
    bias_curve = svp_bias_curve(Is_list, za, zb)

    times, biases, ops = [], [], []
    for Is in Is_list:
        dsi, ssi = dm_eicps(d_full, s_full, int(Is))
        best = np.inf
        for _ in range(n_rep):
            t0 = time.perf_counter()
            n_j = []
            for Hp, tau in zip(H_probe, tau_ref):
                _, _, _, hist = invert_horizontal(np.array([tau]), za, zb, dsi, ssi)
                n_j.append(len(hist))
            best = min(best, time.perf_counter() - t0)
        times.append(best / len(H_probe) * 1e3)          # ms/次
        biases.append(bias_curve[float(Is)])
        ops.append(float(Is) * float(np.mean(n_j)))
    return dict(Is=Is_list, t_ms=np.array(times), bias=np.array(biases),
                ops=np.array(ops), n_probe=len(H_probe))


def fig_realtime(res):
    """双纵轴折中图：随简化特征点数变化的距离偏差与逐层运算次数。

    右侧不用 PC 实测耗时作图，因为该耗时以解释器开销为主、随 $I_s$ 近乎持平，
    画出来会掩盖真正的规模关系；改用与平台无关的 $I_s\\cdot j$ 逐层运算次数，
    PC 耗时只在正文中以量级说明。
    """
    Is = res["Is"]
    fig, ax = plt.subplots(figsize=(5.4, 2.9))
    ax.loglog(Is, np.maximum(res["bias"], 1e-3), "o-", ms=3.2, lw=1.1,
              color="#c0392b", label="水平距离偏差 RMS")
    ax.set_xlabel("简化特征点数 $I_s$")
    ax.set_ylabel("距离偏差 RMS / m", color="#c0392b")
    sci_axis(ax, "x")
    sci_axis(ax, "y")
    ax.grid(alpha=0.25, lw=0.4, which="both")
    ax.tick_params(axis="y", labelcolor="#c0392b")
    i20 = int(np.argmin(np.abs(Is - IS_ADOPT)))
    ax.axvline(Is[i20], ls=":", lw=0.9, color="0.45")
    ax.annotate("本文取 $I_s=%d$" % IS_ADOPT, xy=(Is[i20], max(res["bias"][i20], 1e-3)),
                xytext=(0.40, 0.90), textcoords="axes fraction", fontsize=6.8,
                color="0.3",
                arrowprops=dict(arrowstyle="->", lw=0.6, color="0.5"))

    ax2 = ax.twinx()
    ax2.loglog(Is, res["ops"], "s--", ms=3.0, lw=1.0, color="#1f6f8b",
               label="逐层运算次数 $I_s\\cdot j$")
    ax2.set_ylabel("单次解算逐层运算次数", color="#1f6f8b")
    sci_axis(ax2, "y")
    ax2.tick_params(axis="y", labelcolor="#1f6f8b")

    h1, l1 = ax.get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    ax.legend(h1 + h2, l1 + l2, fontsize=6.6, loc="lower left",
              bbox_to_anchor=(0.02, 0.36), frameon=True,
              facecolor="white", framealpha=0.92, edgecolor="none")
    fig.tight_layout()
    fig.savefig(os.path.join(FIGDIR, "sim_realtime.pdf"))
    plt.close(fig)


# --------------------------------------------------------------------------
# 首达径检测：匹配滤波 + 门限 + 保护区间
# --------------------------------------------------------------------------
DET = dict(
    fs=32e3,            # 测距仿真独立取 32 kHz；通信链路取表 3-4 的 62.5 kHz
    tp=16e-3,           # 单个 LFM 时宽（测距仿真的独立取值）
    bp=4e3,             # 调频带宽
    fp0=9e3,            # 起始频率
    taper=0.10,         # 两端 Tukey 型渐变占时宽的比例
    delays=np.array([0.0, 6.1e-3, 32.5e-3]),   # 直达/海面反射/海底反射
    amps=np.array([1.00, 1.15, 0.45]),        # 未归一幅度
    lead=20e-3, tail=60e-3,
    pfa_frame=1e-2,     # 单帧允许的虚警概率
    guard=1.0e-3,       # 保护区间 Δ_b
    space=0.5e-3,       # 最小峰间隔 Δ_p
    esn0=np.arange(10.0, 30.1, 2.0),
    n_mc=400,
    seed=2024,
)

# 误差预算取用的工作信噪比：取误锁比例已归零的最低一档，使“检测误差”一项
# 只反映正确锁定时的时延精度，而不混入误锁样本的巨量偏差。
OP_ESN0 = 22.0


def lfm_pulse(cfg=None):
    """式 (4-4) 的离散 LFM，两端加 Tukey 渐变以压低距离旁瓣，单位能量。"""
    cfg = DET if cfg is None else cfg
    fs, tp, bp = cfg["fs"], cfg["tp"], cfg["bp"]
    n = int(round(tp * fs))
    t = np.arange(n) / fs
    s = np.exp(2j * np.pi * (cfg["fp0"] * t + 0.5 * (bp / tp) * t**2))
    nt = max(int(round(cfg["taper"] * n)), 1)
    k = np.arange(nt)
    ramp = 0.5 * (1.0 - np.cos(np.pi * k / max(nt - 1, 1)))
    w = np.ones(n)
    w[:nt] = ramp
    w[-nt:] = ramp[::-1]
    s = s * w
    return s / np.sqrt(np.sum(np.abs(s) ** 2))


def matched_filter(r, ref):
    """式 (4-3)：返回 y[i] 对应参考信号起点位于样点 i。"""
    n = ref.size
    nfft = 1 << int(np.ceil(np.log2(r.size + n)))
    Y = np.fft.fft(r, nfft)
    H = np.fft.fft(np.conj(ref[::-1]), nfft)
    return np.fft.ifft(Y * H)[n - 1: n - 1 + r.size - n + 1]


def det_frame(esn0, ref, cfg, rng):
    """按给定 Es/N0（复样点噪声方差为 1）合成一帧接收信号。"""
    n = ref.size
    lead = int(round(cfg["lead"] * cfg["fs"]))
    tail = int(round(cfg["tail"] * cfg["fs"]))
    a = cfg["amps"] / np.sqrt(np.sum(cfg["amps"] ** 2))
    g = np.sqrt(10.0 ** (esn0 / 10.0))
    r = np.zeros(lead + n + tail, complex)
    for dd, aa in zip(cfg["delays"], a):
        k = lead + int(round(dd * cfg["fs"]))
        r[k:k + n] += aa * g * ref
    r += (rng.standard_normal(r.size) + 1j * rng.standard_normal(r.size)) / np.sqrt(2.0)
    return r, lead


def parabolic_peak(a, p):
    """三点抛物线插值，把样点峰细化到亚样点；偏离过大时退回样点值。"""
    if p <= 0 or p >= a.size - 1:
        return float(p)
    y0, y1, y2 = a[p - 1], a[p], a[p + 1]
    den = y0 - 2.0 * y1 + y2
    if abs(den) < 1e-18:
        return float(p)
    d = 0.5 * (y0 - y2) / den
    return float(p) + (d if abs(d) <= 0.5 else 0.0)


def first_arrival(a, gamma, cfg=None):
    """式 (4-5) 的双参数判据：返回首达径样点位置，无候选峰时返回 None。"""
    cfg = DET if cfg is None else cfg
    dp = int(round(cfg["space"] * cfg["fs"]))
    pk = np.flatnonzero((a[1:-1] > a[:-2]) & (a[1:-1] >= a[2:]) & (a[1:-1] > gamma)) + 1
    if pk.size == 0:
        return None
    keep = [int(pk[0])]
    for p in pk[1:]:
        if p - keep[-1] < dp:
            if a[p] > a[keep[-1]]:
                keep[-1] = int(p)
        else:
            keep.append(int(p))
    return keep[0]


def run_first_arrival(cfg=None):
    """扫描 Es/N0，比较首达径判决与最大峰判决的时延误差。"""
    cfg = DET if cfg is None else cfg
    ref = lfm_pulse(cfg)
    n = ref.size
    lead = int(round(cfg["lead"] * cfg["fs"]))
    n_tot = lead + n + int(round(cfg["tail"] * cfg["fs"]))

    # 门限按式 (4-6) 反解：N_w 为匹配滤波输出的独立分辨单元数
    n_w = int(round(cfg["bp"] * n_tot / cfg["fs"]))
    gamma = np.sqrt(2.0 * np.log(n_w / cfg["pfa_frame"]))

    rng = np.random.default_rng(cfg["seed"])
    out = dict(esn0=[], fa_bias=[], fa_rms=[], fa_rms_all=[], pk_bias=[], pk_rms=[],
               miss=[], wrong=[], n_valid=[], gamma=gamma, n_cell=n_w)
    for es in cfg["esn0"]:
        # e_fa 只统计正确锁定（|e|<=400 μs）的样本；误锁比例在 (c) 中单列，
        # 否则单个误锁样本会把 RMS 拉高一个量级，掩盖正确锁定时的精度。
        # 最大峰判决不受该门限约束：它锁定的就是最强反射径，其偏差为结构性偏差，
        # 若也按 400 μs 剔除，图(b)就看不到“最大峰始终偏大”这一事实。
        e_fa, e_pk, miss, wrong = [], [], 0, 0
        e_fa_all = []
        for _ in range(cfg["n_mc"]):
            r, ld = det_frame(es, ref, cfg, rng)
            a = np.abs(matched_filter(r, ref))
            e_pk.append((parabolic_peak(a, int(np.argmax(a))) - ld) / cfg["fs"] * 1e6)
            p = first_arrival(a, gamma, cfg)
            if p is None:
                miss += 1
                continue
            e = (parabolic_peak(a, p) - ld) / cfg["fs"] * 1e6
            e_fa_all.append(e)
            if abs(e) > 400.0:
                wrong += 1
            else:
                e_fa.append(e)

        ok = len(e_fa) >= 20
        e_fa = np.array(e_fa, float)
        e_pk = np.array(e_pk, float)
        out["esn0"].append(float(es))
        out["n_valid"].append(len(e_fa))
        out["fa_bias"].append(float(np.mean(e_fa)) if ok else np.nan)
        out["fa_rms"].append(float(np.sqrt(np.mean(e_fa ** 2))) if ok else np.nan)
        # 未剔除误锁样本的 RMS：进入距离误差预算时应使用此项
        out["fa_rms_all"].append(float(np.sqrt(np.mean(np.square(e_fa_all))))
                                 if e_fa_all else np.nan)
        out["pk_bias"].append(float(np.mean(e_pk)) if e_pk.size else np.nan)
        out["pk_rms"].append(float(np.sqrt(np.mean(e_pk ** 2))) if e_pk.size else np.nan)
        out["miss"].append(100.0 * miss / cfg["n_mc"])
        out["wrong"].append(100.0 * wrong / cfg["n_mc"])
    return out


def fig_first_arrival(res, cfg=None):
    cfg = DET if cfg is None else cfg
    ref = lfm_pulse(cfg)
    lead = int(round(cfg["lead"] * cfg["fs"]))
    rng = np.random.default_rng(cfg["seed"] + 1)
    r, ld = det_frame(18.0, ref, cfg, rng)
    a = np.abs(matched_filter(r, ref))

    lo, hi = max(0, ld - int(1.0e-3 * cfg["fs"])), min(a.size, ld + int(39.0e-3 * cfg["fs"]))
    idx = np.arange(lo, hi)
    db = 20.0 * np.log10(np.maximum(a[idx], 1e-6))
    p_fa = first_arrival(a, res["gamma"], cfg)
    p_pk = int(np.argmax(a))

    fig, axes = plt.subplots(1, 3, figsize=(6.7, 2.8))

    ax = axes[0]
    ax.plot((idx - ld) / cfg["fs"] * 1e3, db, "-", lw=0.9, color="#1f6f8b",
            label="匹配滤波输出")
    ax.axhline(20 * np.log10(res["gamma"]), ls="--", lw=0.8, color="#c0392b",
               label="门限 $\\gamma$")
    if p_fa is not None:
        ax.plot((parabolic_peak(a, p_fa) - ld) / cfg["fs"] * 1e3,
                20 * np.log10(a[p_fa]), "o", ms=5.0, mfc="none", mew=1.1,
                color="#c0392b", label="首达径")
    ax.plot((parabolic_peak(a, p_pk) - ld) / cfg["fs"] * 1e3,
            20 * np.log10(a[p_pk]), "s", ms=4.4, mfc="none", mew=1.1,
            color="#2c3e50", label="最大峰")
    ax.set_xlabel("相对直达时刻 / ms")
    ax.set_ylabel("$20\\lg|y|/\\sigma_n$ / dB")
    ax.set_xlim(-0.5, 8.5)
    ax.set_ylim(-30, 34)
    ax.grid(alpha=0.25, lw=0.4)
    ax.legend(fontsize=6.2, loc="upper right", handlelength=1.3, ncol=2,
              borderpad=0.2, labelspacing=0.15, columnspacing=0.8)
    ax.text(0.5, -0.32, "(a) 匹配滤波输出与门限", transform=ax.transAxes, ha="center", va="top", fontsize=9.5)

    ax = axes[1]
    es = np.array(res["esn0"])
    fa_rms = np.ma.masked_invalid(np.array(res["fa_rms"], float))
    fa_bias = np.ma.masked_invalid(np.array(res["fa_bias"], float))
    ax.plot(es, fa_rms, "o-", ms=3, lw=1.0, color="#c0392b", label="首达径：RMS")
    ax.plot(es, fa_bias, "o--", ms=2.6, lw=0.8, color="#e59866", label="首达径：偏差")
    ax.plot(es, np.ma.masked_invalid(np.array(res["pk_bias"], float)), "s-", ms=2.8,
            lw=1.0, color="0.20", label="最大峰：偏差")
    ax.axhline(0, lw=0.5, color="0.4")
    ax.set_xlabel("$E_s/N_0$ / dB")
    ax.set_ylabel("时延误差（正确锁定）/ μs")
    ax.set_yscale("symlog", linthresh=100.0)
    ax.set_yticks([0, 100, 1000, 10000])
    ax.set_yticklabels(["0", "100", "1000", "$10^4$"])
    ax.set_ylim(-60, 1.4e4)
    ax.grid(alpha=0.25, lw=0.4)
    ax.legend(fontsize=6.2, loc="center right", ncol=1, handlelength=1.3,
              borderpad=0.25, labelspacing=0.18,
              frameon=True, facecolor="white", framealpha=0.90, edgecolor="none")
    ax.text(0.5, -0.32, "(b) 正确锁定时的时延误差", transform=ax.transAxes, ha="center", va="top", fontsize=9.5)

    ax = axes[2]
    ax.plot(es, res["miss"], "o-", ms=3, lw=1.0, color="#1f6f8b", label="漏检")
    ax.plot(es, res["wrong"], "s--", ms=2.8, lw=1.0, color="#d68910", label="误锁后续路径")
    ax.set_xlabel("$E_s/N_0$ / dB")
    ax.set_ylabel("比例 / %")
    ax.set_ylim(-3, 103)
    ax.grid(alpha=0.25, lw=0.4)
    ax.legend(fontsize=6.2, loc="center right")
    ax.text(0.5, -0.32, "(c) 漏检与误锁比例", transform=ax.transAxes, ha="center", va="top", fontsize=9.5)

    fig.tight_layout(w_pad=1.4)
    fig.savefig(os.path.join(FIGDIR, "sim_first_arrival.pdf"))
    plt.close(fig)


# --------------------------------------------------------------------------
# 计算量与迭代次数
# --------------------------------------------------------------------------
def run_efficiency(za=10.0, zb=950.0, R=2000.0, eps_list=None, Is_list=None):
    """二分迭代次数随容差的变化，以及两种搜索策略的运算次数模型。"""
    eps_list = np.array([1e-3, 1e-4, 1e-5, 1e-6, 1e-7]) if eps_list is None else eps_list
    Is_list = np.array([6, 8, 10, 12, 16, 20, 30, 40, 60, 80, 120, 200, 400, 800, 940],
                       float) if Is_list is None else Is_list

    d_full, s_full = discretize(profile_scs_ctd, za, zb, 1.0)
    d_simp, s_simp = dm_eicps(d_full, s_full, IS_ADOPT)
    tau = tau_of_range(R, za, zb, d_full, s_full)

    iters = []
    for eps in eps_list:
        iters.append(len(bisect(tau, d_simp, s_simp, eps_t=eps, jmax=200)[2]))

    # 角度分辨率由 |dT/dθ| 换算：欲使时延分辨率达 ε_t，需 Δθ ≈ ε_t/|dT/dθ|
    theta_star = bisect(tau, d_simp, s_simp)[0][0]
    h = 1e-4
    dT = (forward(theta_star + h, d_simp, s_simp)[1][0]
          - forward(theta_star - h, d_simp, s_simp)[1][0])
    dTdth = abs(dT / (2 * h))
    eps_t = 1e-6
    n_angle = (np.pi / 2.0) / (eps_t / dTdth)

    n_bis = np.array([len(bisect(tau, d_simp, s_simp, eps_t=eps_t, jmax=200)[2])
                      for _ in [0] * 1])[0]
    ops_sweep = Is_list * n_angle
    ops_bisect = Is_list * n_bis
    ops_full_sweep = (d_full.size - 1) * n_angle

    return dict(eps_list=eps_list, iters=np.array(iters), Is_list=Is_list,
                ops_sweep=ops_sweep, ops_bisect=ops_bisect,
                ops_full_sweep=float(ops_full_sweep), n_angle=float(n_angle),
                n_bisect=int(n_bis), dTdth=float(dTdth), theta_star=float(np.degrees(theta_star)))


def fig_efficiency(res):
    fig, axes = plt.subplots(1, 2, figsize=(6.2, 2.7))

    ax = axes[0]
    eps = np.array(res["eps_list"])
    ax.semilogx(eps * 1e6, res["iters"], "o-", ms=3.4, lw=1.0, color="#c0392b",
                label="实测迭代次数")
    ref = np.log2((np.pi / 2.0) / (eps / res["dTdth"]))
    ax.semilogx(eps * 1e6, ref, "--", lw=0.9, color="0.45",
                label="$\\log_2[(\\pi/2)/\\varepsilon_\\theta]$")
    ax.set_xlabel("时延容差 $\\varepsilon_t$ / μs")
    ax.set_ylabel("二分迭代次数 $j$")
    sci_axis(ax, "x")
    ax.grid(alpha=0.25, lw=0.4, which="both")
    ax.legend(fontsize=6.5, loc="upper right")
    ax.text(0.5, -0.28, "(a) 二分迭代次数", transform=ax.transAxes, ha="center", va="top", fontsize=9.5)

    ax = axes[1]
    Is = np.array(res["Is_list"])
    ax.loglog(Is, res["ops_sweep"], "s--", ms=3, lw=1.0, color="#1f6f8b",
              label="简化剖面 + 角度遍历")
    ax.loglog(Is, res["ops_bisect"], "o-", ms=3, lw=1.0, color="#c0392b",
              label="简化剖面 + 二分（本文）")
    ax.axhline(res["ops_full_sweep"], ls=":", lw=0.9, color="0.45")
    ax.annotate("全分层 + 遍历（$I=940$）", xy=(8, res["ops_full_sweep"]),
                xytext=(0.05, 0.88), textcoords="axes fraction", fontsize=6.2,
                color="0.35", va="top",
                arrowprops=dict(arrowstyle="-", lw=0.5, color="0.55"))
    ax.set_xlabel("简化特征点数 $I_s$")
    ax.set_ylabel("单次测距逐层运算次数")
    ax.set_xscale("log")
    ax.grid(alpha=0.25, lw=0.4, which="both")
    ax.legend(fontsize=6.2, loc="center left", handlelength=1.5,
              borderpad=0.25, labelspacing=0.25)
    ax.text(0.5, -0.28, "(b) 逐层运算次数", transform=ax.transAxes, ha="center", va="top", fontsize=9.5)

    fig.tight_layout()
    fig.savefig(os.path.join(FIGDIR, "sim_efficiency.pdf"))
    plt.close(fig)


# --------------------------------------------------------------------------
# 误差来源归因
# --------------------------------------------------------------------------
def _depth_width(za, zb, R, dz, dz_step=1.0):
    """深度取 zb±δz 时斜距与水平距离的区间宽度（与 fig_depth_interval 同口径）。"""
    d0, s0 = discretize(profile_scs_ctd, za, zb, dz_step)
    tau = tau_of_range(R, za, zb, d0, s0)
    vals_R, vals_H = [], []
    for z in (zb - dz, zb + dz):
        d, s = discretize(profile_scs_ctd, za, z, dz_step)
        theta = bisect(tau, d, s)[0]
        H, _ = forward(theta, d, s)
        vals_H.append(float(H[0]))
        vals_R.append(float(np.sqrt(H[0] ** 2 + (z - za) ** 2)))
    return abs(vals_R[1] - vals_R[0]), abs(vals_H[1] - vals_H[0])


def run_error_budget(za=10.0, zb=950.0, R=2000.0, dz_b=10.0, det=None):
    """在同一距离点上逐项打开误差源，给出各项独立贡献（R=2 km）。"""
    d_scs, s_scs = discretize(profile_scs_ctd, za, zb, 1.0)
    d_smooth, s_smooth = discretize(profile_scs_smooth, za, zb, 1.0)
    d_munk, s_munk = discretize(profile_munk_ref, za, zb, 1.0)
    d30, s30 = dm_eicps(d_scs, s_scs, IS_ADOPT)
    d6, s6 = dm_eicps(d_scs, s_scs, 6)
    tau = tau_of_range(R, za, zb, d_scs, s_scs)

    # 剖面失配：以另一条剖面作为“真值”生成时延，再用南海实测 CTD 剖面反演
    def mismatch(dt, st):
        t = tau_of_range(R, za, zb, dt, st)
        return abs(float(invert_range(t, za, zb, d_scs, s_scs)[0][0]) - R)

    # 检测误差：取误锁比例已归零的最低信噪比处的 RMS 时延误差
    det = run_first_arrival() if det is None else det
    i_op = int(np.argmin(np.abs(np.array(det["esn0"]) - OP_ESN0)))
    err_t = det["fa_rms_all"][i_op] * 1e-6
    err_det = abs(float(np.subtract(*invert_range(
        np.array([tau - err_t, tau + err_t]), za, zb, d30, s30)[0][::-1]))) / 2.0

    wR, wH = _depth_width(za, zb, R, dz_b)
    c0 = 1500.0
    items = [
        ("检测误差 @%.0f dB" % det["esn0"][i_op], err_det, "观测"),
        ("简化 $I_s=%d$（剖面自身）" % IS_ADOPT, abs(float(invert_range(tau, za, zb, d30, s30)[0][0]) - R), "剖面简化"),
        ("剖面细结构失配", mismatch(d_smooth, s_smooth), "剖面失配"),
        ("简化 $I_s=6$（剖面自身）", abs(float(invert_range(tau, za, zb, d6, s6)[0][0]) - R), "剖面简化"),
        ("深度 $\\delta z_b=%.0f$ m（斜距）" % dz_b, wR, "深度"),
        ("深度 $\\delta z_b=%.0f$ m（水平）" % dz_b, wH, "深度"),
        ("常声速模型", abs(c0 * tau - R), "模型失配"),
        ("经验剖面跨海域失配", mismatch(d_munk, s_munk), "剖面失配"),
    ]
    items.sort(key=lambda kv: kv[1])
    return dict(labels=[k for k, _, _ in items], values=[v for _, v, _ in items],
                kinds=[k for _, _, k in items], R=R, esn0_op=float(det["esn0"][i_op]))


def fig_error_budget(res):
    lab, val, kinds = res["labels"], np.array(res["values"]), res["kinds"]
    palette = {"观测": "#1f6f8b", "剖面简化": "#c0392b",
               "剖面失配": "#d68910", "深度": "#7d3c98", "模型失配": "0.40"}
    fig, ax = plt.subplots(figsize=(5.2, 2.9))
    y = np.arange(len(lab))
    ax.barh(y, val, height=0.60, lw=0, color=[palette[k] for k in kinds], alpha=0.88)
    ax.set_yticks(y)
    ax.set_yticklabels(lab, fontsize=7)
    ax.set_xscale("log")
    ax.set_xlim(1e-2, 2e2)
    ax.set_xlabel("距离误差贡献 / m")
    sci_axis(ax, "x")
    ax.grid(alpha=0.25, lw=0.4, axis="x", which="both")
    ax.set_axisbelow(True)
    for yi, v in zip(y, val):
        ax.text(v * 1.18, yi, "%.3g" % v, va="center", fontsize=6.3)
    handles = [plt.Rectangle((0, 0), 1, 1, lw=0, color=palette[k]) for k in palette]
    ax.legend(handles, list(palette), fontsize=5.8, loc="lower right",
              handlelength=1.0, borderpad=0.3, labelspacing=0.25)
    fig.tight_layout()
    fig.savefig(os.path.join(FIGDIR, "sim_error_budget.pdf"))
    plt.close(fig)


# --------------------------------------------------------------------------
# R1 自检
# --------------------------------------------------------------------------
def check_r1(za=10.0, zb=950.0, R=2000.0):
    d, s = discretize(profile_iso, za, zb, 1.0)
    tau = R / 1500.0
    R_est = invert_range(tau, za, zb, d, s)[0][0]
    return R, float(R_est), float(abs(R_est - R))


def main():
    os.makedirs(FIGDIR, exist_ok=True)
    t_all = time.perf_counter()

    print("[1/11] R1 self-check")
    R, R_est, err = check_r1()
    print("      R_true=%.3f  R_est=%.6f  |dR|=%.2e m" % (R, R_est, err))

    print("[2/11] svp")
    fig_svp()

    print("[3/11] monotone")
    fig_monotone()

    print("[4/11] bisect")
    n_iter, theta_opt = fig_bisect()
    print("      iterations = %d, theta* = %.3f deg" % (n_iter, theta_opt))

    print("[5/11] typical profiles")
    tp = fig_typical_profiles()
    for k, v in tp.items():
        print("      %-5s theta*=%.3f deg  H*=%.3f m  |dx|max=%.2f m"
              % (k, v["theta"], v["H"], v["dev_max"]))

    print("[6/11] convergence")
    cv = fig_convergence()
    for k, v in cv.items():
        print("      %-5s j=%2d  theta*=%.3f deg  |dT/dtheta|=%.4f s/rad  n_angle=%.3e"
              % (k, v["j"], v["theta"], v["dTdth"], v["n_angle"]))

    print("[7/11] baselines (horizontal distance)")
    res, c_eq = run_baselines()
    print("      c_eq = %.3f m/s" % c_eq)
    report = fig_baselines(res)
    for k, v in report.items():
        print("      %s  RMSE=%.3f  RMSE_max=%.3f  rel_max=%.2f%%  bias=%+.3f  max=%.3f  unsolv=%d"
              % (k, v["rmse"], v["rmse_max"], v["rel_max"], v["bias"],
                 v["maxabs"], v["unsolvable"]))

    print("[8/11] realtime")
    rt = run_realtime()
    fig_realtime(rt)
    for Is, t, b, o in zip(rt["Is"], rt["t_ms"], rt["bias"], rt["ops"]):
        print("      Is=%5.0f  t=%.4f ms/次  bias=%.4f m  ops=%8.2e" % (Is, t, b, o))

    print("[9/11] depth interval")
    print("      ", fig_depth_interval())

    print("[10/11] svp tradeoff")
    print("      ", fig_svp_tradeoff())

    print("[11/11] ray paths / first arrival / efficiency / error budget")
    rp = fig_ray_paths()
    print("      theta*=%.3f deg  H*=%.2f m  max|dx|=%.1f m"
          % (rp["theta_sol"], rp["H_sol"], rp["max_dev"]))

    fa = run_first_arrival()
    fig_first_arrival(fa)
    print("      gamma=%.3f (N_cell=%d, Pfa_frame=%.0f%%)"
          % (fa["gamma"], fa["n_cell"], 100 * DET["pfa_frame"]))
    for es, b, r_, m, w in zip(fa["esn0"], fa["fa_bias"], fa["fa_rms"],
                               fa["miss"], fa["wrong"]):
        print("      Es/N0=%4.1f dB  bias=%+8.2f us  rms=%7.2f us  miss=%4.1f%%  wrong=%4.1f%%"
              % (es, b, r_, m, w))

    ef = run_efficiency()
    fig_efficiency(ef)
    print("      theta*=%.3f deg  |dT/dtheta|=%.4f s/rad"
          % (ef["theta_star"], ef["dTdth"]))
    for e, j in zip(ef["eps_list"], ef["iters"]):
        print("      eps_t=%8.1f us -> j=%d" % (e * 1e6, j))
    print("      ops @ Is=%d: sweep=%.3e  bisect=%.3e  full-sweep=%.3e"
          % (IS_ADOPT, IS_ADOPT * ef["n_angle"], IS_ADOPT * ef["n_bisect"],
             ef["ops_full_sweep"]))

    eb = run_error_budget(det=fa)
    fig_error_budget(eb)
    for k, v in zip(eb["labels"], eb["values"]):
        print("      %-32s %.4g m" % (k.replace("$", ""), v))

    print("done in %.1f s; figures ->" % (time.perf_counter() - t_all), FIGDIR)


if __name__ == "__main__":
    main()
