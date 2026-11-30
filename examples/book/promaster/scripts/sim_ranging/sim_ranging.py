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
    "font.size": 9,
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
FIGDIR = os.path.join(ROOT, "figures")

# --------------------------------------------------------------------------
# 声速剖面（典型取值，非实测）
# --------------------------------------------------------------------------
def profile_iso(z):
    return np.full_like(np.asarray(z, float), 1500.0)


def profile_munk(z):
    """Munk 深海剖面：声道轴 1300 m 处 1500 m/s。"""
    z = np.asarray(z, float)
    zeta = 2.0 * (z - 1300.0) / 1300.0
    return 1500.0 * (1.0 + 0.00737 * (zeta - 1.0 + np.exp(-zeta)))


def profile_thermocline(z):
    """强跃层剖面：表层约 1530 m/s，300 m 处降至 1482 m/s，其下缓慢回升。"""
    z = np.asarray(z, float)
    upper = 1530.0 - 48.0 * np.tanh(z / 120.0) / np.tanh(2.5)
    lower = 1482.0 + 0.012 * (z - 300.0)
    return np.where(z <= 300.0, upper, lower)


def profile_measured(z):
    """模拟实测剖面：Munk 主轮廓叠加米级细结构（确定性扰动，可复现）。"""
    z = np.asarray(z, float)
    fine = (
        1.6 * np.sin(2 * np.pi * z / 210.0)
        + 0.9 * np.sin(2 * np.pi * z / 63.0 + 0.7)
        + 0.45 * np.sin(2 * np.pi * z / 23.0 + 1.9)
    )
    return profile_munk(z) + fine


PROFILES = {
    "iso": ("常声速", profile_iso),
    "munk": ("典型深海", profile_munk),
    "thermo": ("强跃层", profile_thermocline),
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


def tau_of_range(R, za, zb, d, s, n=20000):
    """给定真实斜距，反算对应的单程时延。

    先在 H 上解出精确角度（H 同样关于 theta 单调），再前推得 T，
    避免在时延网格上插值引入的不一致（插值误差可达厘米量级，
    会掩盖剖面简化本身的毫米级偏差）。
    """
    H_target = np.sqrt(R ** 2 - (zb - za) ** 2)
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


# --------------------------------------------------------------------------
# 图：声速剖面与简化折线
# --------------------------------------------------------------------------
def fig_svp(z_top=0.0, z_bot=3000.0, R=3000.0):
    """剖面简化的几何形态与距离偏差，合并为双栏图 (a)(b)。"""
    d, s = discretize(profile_measured, z_top, z_bot, 1.0)
    ds, ss = dm_eicps(d, s, 20)
    ds2, ss2 = dm_eicps(d, s, 60)

    # (b) 距离偏差：在斜距上取 RMS，避免单一距离处细结构抵消造成的偶然零值
    # 注意 R 必须大于深度差 |z_b - z_a|，否则 H 无实数解
    R_lo = abs(z_bot - z_top) * 1.07
    is_list = np.array([6, 8, 10, 12, 16, 20, 30, 40, 60, 80, 120], float)
    R_probe = np.linspace(R_lo, 5200.0, 18)
    bias = []
    for Is in is_list:
        dsi, ssi = dm_eicps(d, s, int(Is))
        errs = []
        for R in R_probe:
            tau = tau_of_range(R, z_top, z_bot, d, s)
            ref = invert_range(tau, z_top, z_bot, d, s)[0][0]
            est = invert_range(tau, z_top, z_bot, dsi, ssi)[0][0]
            errs.append(est - ref)
        bias.append(float(np.sqrt(np.mean(np.square(errs)))))
    bias = np.array(bias)

    fig, (ax, ax2) = plt.subplots(
        1, 2, figsize=(6.4, 3.9), gridspec_kw={"width_ratios": [1.0, 1.0]}
    )

    ax.plot(s, d, "-", lw=0.8, color="0.62", label="原始（$I=3000$）")
    ax.plot(ss2, ds2, "-", lw=1.1, color="#1f6f8b", label="简化（$I_s=60$）")
    ax.plot(ss, ds, "o-", ms=1.8, lw=0.9, color="#c0392b", label="简化（$I_s=20$）")
    ax.invert_yaxis()
    ax.set_xlabel("声速 $s$ / (m·s$^{-1}$)")
    ax.set_ylabel("深度 $z$ / m")
    ax.grid(alpha=0.25, lw=0.4)
    ax.legend(loc="upper left", fontsize=6.5)
    ax.set_xlim(1490, 1532)
    ax.text(0.02, 0.02, "(a)", transform=ax.transAxes, fontsize=9, va="bottom")

    inset = ax.inset_axes([0.55, 0.42, 0.44, 0.30])
    lo, hi = 1180.0, 1330.0
    m = (d >= lo) & (d <= hi)
    inset.plot(s[m], d[m], "-", lw=0.8, color="0.62")
    m2 = (ds2 >= lo) & (ds2 <= hi)
    inset.plot(ss2[m2], ds2[m2], "-", lw=1.0, color="#1f6f8b")
    m3 = (ds >= lo) & (ds <= hi)
    inset.plot(ss[m3], ds[m3], "o-", ms=1.5, lw=0.8, color="#c0392b")
    inset.invert_yaxis()
    inset.tick_params(labelsize=5.2, length=1.6, pad=1)
    inset.grid(alpha=0.3, lw=0.3)

    ax2.plot(is_list, bias, "o-", ms=3.0, lw=1.0, color="#c0392b")
    ax2.set_xscale("log")
    ax2.set_yscale("log")
    sci_axis(ax2, "x")
    sci_axis(ax2, "y")
    ax2.set_xlabel("简化特征点数 $I_s$")
    ax2.set_ylabel("距离偏差 RMS / m")
    ax2.grid(alpha=0.25, lw=0.4, which="both")
    ax2.text(0.02, 0.92, "(b)", transform=ax2.transAxes, fontsize=9, va="top")

    fig.tight_layout()
    fig.savefig(os.path.join(FIGDIR, "sim_svp.pdf"))
    plt.close(fig)
    return dict(zip(is_list.tolist(), np.round(bias, 4).tolist()))


# --------------------------------------------------------------------------
# 图：单调性验证
# --------------------------------------------------------------------------
def fig_monotone(za=10.0, zb=1510.0):
    fig, axes = plt.subplots(1, 2, figsize=(6.2, 2.8))
    colors = {"iso": "0.55", "munk": "#c0392b", "thermo": "#1f6f8b"}
    styles = {"iso": "-", "munk": "-", "thermo": "--"}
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
    axes[0].set_ylim(0, 8000)
    axes[1].set_ylim(0, 12)
    for ax in axes:
        ax.set_xlabel("初始掠射角 $\\theta_0$ / (°)")
        ax.set_xlim(0, 90)
        ax.grid(alpha=0.25, lw=0.4)
    axes[0].legend(fontsize=7.5, loc="upper right")
    fig.tight_layout()
    fig.savefig(os.path.join(FIGDIR, "sim_monotone.pdf"))
    plt.close(fig)


# --------------------------------------------------------------------------
# 图：二分收敛
# --------------------------------------------------------------------------
def fig_bisect(za=10.0, zb=1510.0, R=3000.0):
    d, s = discretize(profile_munk, za, zb, 1.0)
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
# 基线误差
# --------------------------------------------------------------------------
CONFIG = dict(
    za=10.0,
    zb=1510.0,
    R_list=np.arange(1600.0, 5001.0, 200.0),
    n_mc=400,
    sigma_t=20e-6,
    p_late=0.06,
    seed=2024,
)


def run_baselines(cfg=CONFIG):
    rng = np.random.default_rng(cfg["seed"])
    za, zb = cfg["za"], cfg["zb"]
    d_full, s_full = discretize(profile_munk, za, zb, 1.0)
    d_simp, s_simp = dm_eicps(d_full, s_full, 20)
    c_eq = equivalent_speed(profile_munk, za, zb)
    c0 = 1500.0

    res = {k: [] for k in ("B0", "B1", "B2", "B3")}
    for R in cfg["R_list"]:
        tau = tau_of_range(R, za, zb, d_full, s_full)
        noise = rng.normal(0.0, cfg["sigma_t"], cfg["n_mc"])
        late = rng.random(cfg["n_mc"]) < cfg["p_late"]
        noise[late] += 3.0 * cfg["sigma_t"]      # 漏检首达径 → 时延偏大
        tau_m = tau + noise

        res["B0"].append(c0 * tau_m)
        res["B1"].append(c_eq * tau_m)
        res["B2"].append(invert_range(tau_m, za, zb, d_simp, s_simp)[0])
        res["B3"].append(invert_range(tau_m, za, zb, d_full, s_full)[0])

    return {k: np.array(v) for k, v in res.items()}, c_eq


def fig_baselines(res, cfg=CONFIG):
    R_list = cfg["R_list"]
    spec = [
        ("B0", "B0 常声速模型", "0.5", "-"),
        ("B1", "B1 等效声速修正", "#1f6f8b", "--"),
        ("B2", "B2 简化剖面 + 二分（本文）", "#c0392b", "-"),
        ("B3", "B3 全分层 + 二分", "0.15", ":"),
    ]
    fig, axes = plt.subplots(1, 2, figsize=(6.3, 2.8))
    for key, lab, col, ls in spec:
        err = res[key] - R_list[:, None]
        axes[0].plot(R_list / 1e3, np.sqrt((err ** 2).mean(axis=1)), ls, color=col, lw=1.1, label=lab)
        axes[1].plot(R_list / 1e3, err.mean(axis=1), ls, color=col, lw=1.1)
    axes[0].set_ylabel("距离 RMSE / m")
    axes[1].set_ylabel("距离偏差 / m")
    for ax in axes:
        ax.set_xlabel("真实斜距 $R$ / km")
        ax.grid(alpha=0.25, lw=0.4)
    axes[0].set_ylim(bottom=0)
    axes[0].legend(fontsize=7, loc="upper left")
    axes[1].axhline(0, lw=0.6, color="0.4")
    fig.tight_layout()
    fig.savefig(os.path.join(FIGDIR, "sim_baselines.pdf"))
    plt.close(fig)

    report = {}
    for key, *_ in spec:
        err = res[key] - R_list[:, None]
        report[key] = dict(
            rmse=float(np.sqrt((err ** 2).mean())),
            bias=float(err.mean()),
            maxabs=float(np.abs(err).max()),
        )
    return report


# --------------------------------------------------------------------------
# 图：深度区间宽度
# --------------------------------------------------------------------------
def fig_depth_interval(za=10.0, zb=1510.0, R=3000.0, dz_step=1.0):
    """深度不确定度引起的区间。对单应答器测距，时延固定时斜距 R 几乎不随
    z_b 变化（声线弧长近似守恒，几何与声线弯曲相互抵消），真正敏感的是水平
    距离 H，故两种区间同图给出。每次按新的 z_b 重新离散，因为 z_b 改变会同时
    改变累加层数与最后一层的截断位置。"""
    d0, s0 = discretize(profile_munk, za, zb, dz_step)
    tau = tau_of_range(R, za, zb, d0, s0)

    dz_list = np.array([0, 1, 2, 3, 5, 8, 10, 15, 20, 30], float)
    wR, wH = [], []
    for dz in dz_list:
        vals_R, vals_H = [], []
        for z in (zb - dz, zb + dz):
            d, s = discretize(profile_munk, za, z, dz_step)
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
def fig_svp_tradeoff(z_top=0.0, z_bot=3000.0, R=3000.0):
    """表 4.2 用的数据（与 fig_svp 的 (b) 栏同一口径）。"""
    d, s = discretize(profile_measured, z_top, z_bot, 1.0)
    R_lo = abs(z_bot - z_top) * 1.07
    R_probe = np.linspace(R_lo, 5200.0, 18)
    is_list = np.array([6, 8, 10, 12, 16, 20, 30, 40, 60, 80, 120], float)
    out = {}
    for Is in is_list:
        dsi, ssi = dm_eicps(d, s, int(Is))
        errs = []
        for Rr in R_probe:
            tau = tau_of_range(Rr, z_top, z_bot, d, s)
            ref = invert_range(tau, z_top, z_bot, d, s)[0][0]
            est = invert_range(tau, z_top, z_bot, dsi, ssi)[0][0]
            errs.append(est - ref)
        out[float(Is)] = float(np.sqrt(np.mean(np.square(errs))))
    return {k: round(v, 4) for k, v in out.items()}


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


def fig_ray_paths(za=10.0, zb=1510.0, R=3000.0, depth=3000.0, dz=1.0):
    """声线追踪：传播路径族、反演解路径，以及声线弯曲相对直线弦的偏离量。

    (a) 全水深视图。声源位于 z_a，声线按初始掠射角排开，海底按深度填充。
    (b) 反演解路径与同深度差的直线弦对比。深海剖面的弯曲量很小
        （5 km 处仅约 0.2 km），在全水深图上不可分辨，故单列此栏量化。
    """
    d_deep, s_deep = discretize(profile_munk, za, depth, dz)
    d, s = discretize(profile_munk, za, zb, dz)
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
    ax.fill_between([-0.5, 15.0], depth, depth + 260, color="#d8b4a0",
                    alpha=0.85, lw=0, zorder=3)
    ax.plot([-0.5, 15.0], [depth, depth], "-", lw=0.9, color="#8c5a45", zorder=4)

    # 反演解：以 3 km 斜距的解路径强调
    xs, zs = ray_path(theta_sol, d, s)[0]
    ax.plot(xs / 1e3, zs, "-", lw=1.7, color="#c0392b", zorder=5,
            label="反演解（$R=3$ km）")
    ax.plot(0.0, za, "*", ms=12, color="#c0392b", zorder=6, label="声源 $z_a$")
    ax.plot(H_sol[0] / 1e3, zb, "o", ms=7, mfc="white", mew=1.4,
            color="#1f3864", zorder=6, label="接收器 $z_b$")

    ax.set_xlabel("水平距离 $x$ / km")
    ax.set_ylabel("深度 $z$ / m")
    ax.invert_yaxis()
    ax.set_xlim(-0.4, 14.6)
    ax.set_ylim(depth + 330, za - 40)
    ax.grid(alpha=0.22, lw=0.4)
    ax.legend(fontsize=7.0, loc="upper right", handlelength=1.6,
              borderpad=0.25, labelspacing=0.25, framealpha=0.92)
    ax.text(13.9, depth - 70, "海底", ha="right", va="bottom", fontsize=7.4,
            color="#8c5a45")
    ax.annotate("掠射角增大", xy=(3.2, 2250), xytext=(6.9, 2080), fontsize=7.6,
                color="0.25", arrowprops=dict(arrowstyle="->", lw=0.6, color="0.45"))
    ax.text(0.03, 0.05, "(a)", transform=ax.transAxes, fontsize=9, va="bottom")

    # ---- (b) 弯曲量：与直线弦的偏离 -------------------------------------
    ax = axes[1]
    spec = [(1600.0, "#1f6f8b", "--"), (3000.0, "#c0392b", "-"),
            (5000.0, "#d68910", "-.")]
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
    ax.set_ylim(zb + 90, za - 40)
    ax.grid(alpha=0.25, lw=0.4)
    ax.legend(fontsize=7.0, loc="lower right", handlelength=2.0,
              borderpad=0.25, labelspacing=0.3)
    ax.text(0.97, 0.95, "(b)", transform=ax.transAxes, fontsize=9,
            va="top", ha="right")
    ax.annotate("声线比直线弦长\n（按弧线传播）", xy=(30, 560),
                xytext=(110, 980), fontsize=7.0, color="0.3",
                arrowprops=dict(arrowstyle="->", lw=0.55, color="0.5"))

    fig.tight_layout(w_pad=1.3)
    fig.savefig(os.path.join(FIGDIR, "sim_ray_paths.pdf"))
    plt.close(fig)
    return dict(theta_sol=float(np.degrees(theta_sol)), H_sol=float(H_sol[0]),
                tau_sol=float(tau), max_dev=float(max_dev))


# --------------------------------------------------------------------------
# 首达径检测：匹配滤波 + 门限 + 保护区间
# --------------------------------------------------------------------------
DET = dict(
    fs=32e3,            # 测距仿真独立取 32 kHz；通信链路取表 3-4 的 62.5 kHz
    tp=16e-3,           # 单个 LFM 时宽（测距仿真的独立取值）
    bp=4e3,             # 调频带宽
    fp0=9e3,            # 起始频率
    taper=0.10,         # 两端 Tukey 型渐变占时宽的比例
    delays=np.array([0.0, 2.2e-3, 5.0e-3]),   # 直达/海面反射/海底反射
    amps=np.array([1.00, 1.15, 0.45]),        # 未归一幅度
    lead=20e-3, tail=20e-3,
    pfa_frame=1e-2,     # 单帧允许的虚警概率
    guard=1.0e-3,       # 保护区间 Δ_b
    space=0.5e-3,       # 最小峰间隔 Δ_p
    esn0=np.arange(10.0, 30.1, 2.0),
    n_mc=400,
    seed=2024,
)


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
        # e_fa/e_pk 只统计正确锁定（|e|<=400 μs）的样本；误锁比例在 (c) 中单列，
        # 否则单个误锁样本会把 RMS 拉高一个量级，掩盖正确锁定时的精度。
        e_fa, e_pk, miss, wrong = [], [], 0, 0
        e_fa_all = []
        for _ in range(cfg["n_mc"]):
            r, ld = det_frame(es, ref, cfg, rng)
            a = np.abs(matched_filter(r, ref))
            epk = (parabolic_peak(a, int(np.argmax(a))) - ld) / cfg["fs"] * 1e6
            if abs(epk) <= 400.0:
                e_pk.append(epk)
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

    lo, hi = max(0, ld - int(1.0e-3 * cfg["fs"])), min(a.size, ld + int(9.0e-3 * cfg["fs"]))
    idx = np.arange(lo, hi)
    db = 20.0 * np.log10(np.maximum(a[idx], 1e-6))
    p_fa = first_arrival(a, res["gamma"], cfg)
    p_pk = int(np.argmax(a))

    fig, axes = plt.subplots(1, 3, figsize=(6.7, 2.6))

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
    ax.text(0.03, 0.05, "(a)", transform=ax.transAxes, fontsize=9, va="bottom")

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
    ax.legend(fontsize=6.2, loc="upper right", ncol=1, handlelength=1.3,
              borderpad=0.2, labelspacing=0.15)
    ax.text(0.03, 0.05, "(b)", transform=ax.transAxes, fontsize=9, va="bottom")

    ax = axes[2]
    ax.plot(es, res["miss"], "o-", ms=3, lw=1.0, color="#1f6f8b", label="漏检")
    ax.plot(es, res["wrong"], "s--", ms=2.8, lw=1.0, color="#d68910", label="误锁后续路径")
    ax.set_xlabel("$E_s/N_0$ / dB")
    ax.set_ylabel("比例 / \\%")
    ax.set_ylim(-3, 103)
    ax.grid(alpha=0.25, lw=0.4)
    ax.legend(fontsize=6.2, loc="center right")
    ax.text(0.03, 0.95, "(c)", transform=ax.transAxes, fontsize=9, va="top")

    fig.tight_layout(w_pad=1.4)
    fig.savefig(os.path.join(FIGDIR, "sim_first_arrival.pdf"))
    plt.close(fig)


# --------------------------------------------------------------------------
# 计算量与迭代次数
# --------------------------------------------------------------------------
def run_efficiency(za=10.0, zb=1510.0, R=3000.0, eps_list=None, Is_list=None):
    """二分迭代次数随容差的变化，以及两种搜索策略的运算次数模型。"""
    eps_list = np.array([1e-3, 1e-4, 1e-5, 1e-6, 1e-7]) if eps_list is None else eps_list
    Is_list = np.array([6, 8, 10, 12, 16, 20, 30, 40, 60, 80, 120, 200, 400, 800, 1500],
                       float) if Is_list is None else Is_list

    d_full, s_full = discretize(profile_munk, za, zb, 1.0)
    d_simp, s_simp = dm_eicps(d_full, s_full, 20)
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
    ax.text(0.03, 0.05, "(a)", transform=ax.transAxes, fontsize=9, va="bottom")

    ax = axes[1]
    Is = np.array(res["Is_list"])
    ax.loglog(Is, res["ops_sweep"], "s--", ms=3, lw=1.0, color="#1f6f8b",
              label="简化剖面 + 角度遍历")
    ax.loglog(Is, res["ops_bisect"], "o-", ms=3, lw=1.0, color="#c0392b",
              label="简化剖面 + 二分（本文）")
    ax.axhline(res["ops_full_sweep"], ls=":", lw=0.9, color="0.45")
    ax.annotate("全分层 + 遍历（$I=1500$）", xy=(8, res["ops_full_sweep"]),
                xytext=(0.05, 0.88), textcoords="axes fraction", fontsize=6.2,
                color="0.35", va="top",
                arrowprops=dict(arrowstyle="-", lw=0.5, color="0.55"))
    ax.set_xlabel("简化特征点数 $I_s$")
    ax.set_ylabel("单次测距逐层运算次数")
    ax.set_xscale("log")
    ax.grid(alpha=0.25, lw=0.4, which="both")
    ax.legend(fontsize=6.2, loc="center left", handlelength=1.5,
              borderpad=0.25, labelspacing=0.25)
    ax.text(0.97, 0.05, "(b)", transform=ax.transAxes, fontsize=9, va="bottom", ha="right")

    fig.tight_layout()
    fig.savefig(os.path.join(FIGDIR, "sim_efficiency.pdf"))
    plt.close(fig)


# --------------------------------------------------------------------------
# 误差来源归因
# --------------------------------------------------------------------------
def _depth_width(za, zb, R, dz, dz_step=1.0):
    """深度取 zb±δz 时斜距与水平距离的区间宽度（与 fig_depth_interval 同口径）。"""
    d0, s0 = discretize(profile_munk, za, zb, dz_step)
    tau = tau_of_range(R, za, zb, d0, s0)
    vals_R, vals_H = [], []
    for z in (zb - dz, zb + dz):
        d, s = discretize(profile_munk, za, z, dz_step)
        theta = bisect(tau, d, s)[0]
        H, _ = forward(theta, d, s)
        vals_H.append(float(H[0]))
        vals_R.append(float(np.sqrt(H[0] ** 2 + (z - za) ** 2)))
    return abs(vals_R[1] - vals_R[0]), abs(vals_H[1] - vals_H[0])


def run_error_budget(za=10.0, zb=1510.0, R=3000.0, dz_b=10.0, det=None):
    """在同一距离点上逐项打开误差源，给出各项独立贡献（R=3 km）。"""
    d_munk, s_munk = discretize(profile_munk, za, zb, 1.0)
    d_meas, s_meas = discretize(profile_measured, za, zb, 1.0)
    d_therm, s_therm = discretize(profile_thermocline, za, zb, 1.0)
    d20, s20 = dm_eicps(d_munk, s_munk, 20)
    d6, s6 = dm_eicps(d_munk, s_munk, 6)
    tau = tau_of_range(R, za, zb, d_munk, s_munk)

    # 剖面失配：以另一条剖面作为“真值”生成时延，再用 Munk 剖面反演
    def mismatch(dt, st):
        t = tau_of_range(R, za, zb, dt, st)
        return abs(float(invert_range(t, za, zb, d_munk, s_munk)[0][0]) - R)

    # 检测误差：取误锁比例已降为零的最低信噪比（20 dB）处的 RMS 时延误差
    det = run_first_arrival() if det is None else det
    i_op = int(np.argmin(np.abs(np.array(det["esn0"]) - 20.0)))
    err_t = det["fa_rms_all"][i_op] * 1e-6
    err_det = abs(float(np.subtract(*invert_range(
        np.array([tau - err_t, tau + err_t]), za, zb, d20, s20)[0][::-1]))) / 2.0

    wR, wH = _depth_width(za, zb, R, dz_b)
    c0 = 1500.0
    items = [
        ("检测误差 @%.0f dB" % det["esn0"][i_op], err_det, "观测"),
        ("简化 $I_s=20$（剖面自身）", abs(float(invert_range(tau, za, zb, d20, s20)[0][0]) - R), "剖面简化"),
        ("剖面细结构失配", mismatch(d_meas, s_meas), "剖面失配"),
        ("简化 $I_s=6$（剖面自身）", abs(float(invert_range(tau, za, zb, d6, s6)[0][0]) - R), "剖面简化"),
        ("深度 $\\delta z_b=%.0f$ m（斜距）" % dz_b, wR, "深度"),
        ("深度 $\\delta z_b=%.0f$ m（水平）" % dz_b, wH, "深度"),
        ("常声速模型", abs(c0 * tau - R), "模型失配"),
        ("剖面跨海域失配", mismatch(d_therm, s_therm), "剖面失配"),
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
def check_r1(za=10.0, zb=1510.0, R=3000.0):
    d, s = discretize(profile_iso, za, zb, 1.0)
    tau = R / 1500.0
    R_est = invert_range(tau, za, zb, d, s)[0][0]
    return R, float(R_est), float(abs(R_est - R))


def main():
    os.makedirs(FIGDIR, exist_ok=True)
    t_all = time.perf_counter()

    print("[1/9] R1 self-check")
    R, R_est, err = check_r1()
    print("      R_true=%.3f  R_est=%.6f  |dR|=%.2e m" % (R, R_est, err))

    print("[2/9] svp")
    fig_svp()

    print("[3/9] monotone")
    fig_monotone()

    print("[4/9] bisect")
    n_iter, theta_opt = fig_bisect()
    print("      iterations = %d, theta* = %.3f deg" % (n_iter, theta_opt))

    print("[5/9] baselines")
    res, c_eq = run_baselines()
    print("      c_eq = %.3f m/s" % c_eq)
    report = fig_baselines(res)
    for k, v in report.items():
        print("      %s  RMSE=%.3f  bias=%+.3f  max=%.3f m" %
              (k, v["rmse"], v["bias"], v["maxabs"]))

    print("[6/9] depth interval")
    print("      ", fig_depth_interval())

    print("[7/9] svp tradeoff")
    print("      ", fig_svp_tradeoff())

    print("[8/9] ray paths")
    rp = fig_ray_paths()
    print("      theta*=%.3f deg  H*=%.2f m  max|dx|=%.1f m"
          % (rp["theta_sol"], rp["H_sol"], rp["max_dev"]))

    print("[9/9] first arrival / efficiency / error budget")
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
    print("      ops @ Is=20: sweep=%.3e  bisect=%.3e  full-sweep=%.3e"
          % (ef["Is_list"][5] * ef["n_angle"], ef["Is_list"][5] * ef["n_bisect"],
             ef["ops_full_sweep"]))

    eb = run_error_budget(det=fa)
    fig_error_budget(eb)
    for k, v in zip(eb["labels"], eb["values"]):
        print("      %-32s %.4g m" % (k.replace("$", ""), v))

    print("done in %.1f s; figures ->" % (time.perf_counter() - t_all), FIGDIR)


if __name__ == "__main__":
    main()
