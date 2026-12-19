# -*- coding: utf-8 -*-
"""第 3 章 SFH-MFSK 通信仿真脚本。

按正负扫频双 LFM 前导（无跳频同步字段）与并行自适应 Notch 解调实现
链路、同步与误码统计，生成第 3.4 节所需的五幅仿真图。

用法：
    python scripts/sim_sfh_mfsk/sim_sfh_mfsk.py

输出 figures/chap03fig/sim_sfh_*.pdf。脚本中的全部数值均为模型参数（典型取值），
不是实测值；替换实测参数时只需改 CONFIG、SCENARIOS 与 band_response()。
"""

from __future__ import annotations

import math
import multiprocessing as mp
import os
import time

for _env in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ.setdefault(_env, "1")

import matplotlib
import numpy as np
try:
    from scipy import fft as _fft_mod
except Exception:
    _fft_mod = np.fft

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker

plt.rcParams.update({
    "font.family": "serif",
    "font.serif": ["SimSun", "Songti SC", "Noto Serif CJK SC", "DejaVu Serif"],
    "font.size": 9.5,
    "axes.linewidth": 0.6,
    # SimSun 不含 U+2212，负号统一交给 mathtext
    "axes.unicode_minus": False,
    "mathtext.fontset": "stix",
    "legend.frameon": False,
    "lines.linewidth": 1.0,
    "lines.markersize": 3.6,
    "savefig.bbox": "tight",
    "savefig.pad_inches": 0.02,
})

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
FIGDIR = os.path.join(ROOT, "figures", "chap03fig")

# --------------------------------------------------------------------------
# 参数（正文表 3-4 的仿真取值）
# --------------------------------------------------------------------------
CONFIG = {
    "fs": 62500.0,      # 采样率 Hz，覆盖 9--13 kHz 通带
    "f_lo": 9000.0,     # 通带下边沿 Hz
    "f_hi": 13000.0,    # 通带上边沿 Hz
    "df": 250.0,        # MFSK 子频点间隔 Hz
    "M": 4,             # MFSK 进制数
    "n_f": 4,           # 跳频点数
    "f_hop0": 9000.0,   # 最低跳频基准 Hz
    "f_hop_step": 1000.0,  # 跳频基准间隔 Hz，留出 M*df 的过渡带
    "ts": 30e-3,        # MFSK 符号周期 s（T_s = 1875 样点），与正文表 3-4 一致
    "n_sym_hop": 2,     # 每跳承载的 MFSK 符号数（慢跳频：一跳两符号）
    "t_on": 20e-3,      # 单个 MFSK 单音的发声时长 s，余下 10 ms 为该符号的保护间隔
    "tp": 128e-3,       # 单个 LFM 时宽 s，处理增益 10lg(Bp*Tp) = 27.1 dB
    "bp": 4000.0,       # LFM 带宽 Hz
    "r_repeat": 2,      # 前导脉冲数：2（先上扫频 LFM 后下扫频 LFM）
    "tgp": 4e-3,        # LFM 间保护间隔 s
    "ns": 0,            # 去除跳频同步字段，前导后直接进入数据段
    "nd": 40,           # 数据段符号数（每 2 个符号共用一跳，共 20 跳）
    "mu": 1.0 / 128.0,  # 归一化步长；要求 1/(2mu) << 20 ms 的 1250 点
                        # 发声段，取 mu=1/128 使收敛时间常数约 128 点，
                        # 仅占发声段的 1/10
    "lam": 0.995,       # 功率遗忘因子 lambda
    "eps_p": 1e-6,      # 功率递推防零除
    "gamma_h": 0.05,    # 包络判决门限 gamma_H
    "gamma_lam": 150.0,       # 单段 LFM（B2）归一化相关门限 gamma_{Lambda,1}
    "gamma_lam_dual": 180.0,  # 正负扫频双 LFM 联合累加门限 gamma_{Lambda,2}（40次纯噪声最大 130.7，P_fa=0）
    "tg": 1e-3,         # 保护间隔 T_g
    "t_wake": 0.0,      # 硬件休眠唤醒电路（1 s/13 kHz）先触发采样就绪再发通信帧，无帧首截断
    "warm_frac": 0.5,   # 包络平均跳过的收敛暂态比例，见式 (3-29)
    "t_idle": 128e-3,   # 帧前的空闲监听段，用于估计噪声底 sigma_n^2
    "n_frames": 100,    # 每个蒙特卡洛点的帧数 N_fr，见正文表 3-4
    "workers": 0,       # 并行进程数，0 表示取 os.cpu_count()
    "seed": 2024,
}
CONFIG["th"] = CONFIG["n_sym_hop"] * CONFIG["ts"]    # 慢跳频：一跳两符号，T_h = 2T_s = 60 ms
CONFIG["nsamp_hop"] = int(round(CONFIG["th"] * CONFIG["fs"]))
CONFIG["nsamp_on"] = int(round(CONFIG["t_on"] * CONFIG["fs"]))
# 每个符号的样点数（发声段 + 保护间隔），一跳含 n_sym_hop 个符号
CONFIG["nsamp_sym"] = int(round(CONFIG["ts"] * CONFIG["fs"]))
CONFIG["nsamp_guard"] = CONFIG["nsamp_sym"] - CONFIG["nsamp_on"]
CONFIG["nbits_hop"] = int(round(math.log2(CONFIG["M"])))
# 段内跳数：同步字段 ns 跳，数据段由符号数折算为跳数（每跳 n_sym_hop 个符号）
CONFIG["nd_hop"] = int(math.ceil(CONFIG["nd"] / CONFIG["n_sym_hop"]))
# 四条支路占用的带宽为 M*df，跳频基准须等间隔错开，避免相邻跳的子频点重叠
CONFIG["n_f"] = int(min(CONFIG["n_f"],
                        (CONFIG["f_hi"] - CONFIG["f_hop0"] - (CONFIG["M"] - 1) * CONFIG["df"])
                        / CONFIG["f_hop_step"] + 1))
# 双扫频前导默认取 r_repeat = 2（上扫频 + 下扫频），不再依赖唤醒窗口截断反推
CONFIG["r_repeat"] = 2

SOUND_SPEED = 1500.0   # m/s
F_CARRIER = 11000.0    # 频偏折算的参考载频 Hz
# S4 的干扰方不知道跳频图案，只能占据一个固定窄带；取通带中部
JAM_F = 11000.0
JAM_BW = 1000.0

# 场景定义：S1 仅 AWGN；S2 加多径；S3 再多普勒；S4 再窄带干扰
SCENARIOS = {
    "S1": dict(alpha=[1.0], tau=[0.0], ripple=False),
    "S2": dict(alpha=[1.0, -0.50, 0.32], tau=[0.0, 1.5e-3, 3.5e-3], ripple=True),
    "S3": dict(alpha=[1.0, -0.50, 0.32], tau=[0.0, 1.5e-3, 3.5e-3], ripple=True, v=0.3),
    "S4": dict(alpha=[1.0, -0.50, 0.32], tau=[0.0, 1.5e-3, 3.5e-3], ripple=True, v=0.3),
}


def band_response(f):
    """通带内换能器与信道的综合起伏（模型参数）。

    S1 保持平坦，使结果可与式 (2-9) 逐点对照；S2 及之后才计入起伏。
    """
    return max(0.20, 1.0 + 0.40 * math.sin(2 * math.pi * (f - 9000.0) / 2600.0))


# --------------------------------------------------------------------------
# 跳频序列：m 序列 + 宽间隔随机平移替代（式 (3-17)(3-18)）
# --------------------------------------------------------------------------
def m_sequence(degree=4):
    """x^4+x+1 的 m 序列，周期 15。"""
    state = [1, 0, 0, 0]
    out = []
    for _ in range(2 ** degree - 1):
        out.append(state[-1])
        state = [state[3] ^ state[0]] + state[:3]
    return out


def hopping_sequence(length, n_f, d_min=2, seed=0):
    """候选频隙由 m 序列状态给出，再按门限做确定性随机替代。"""
    bits = m_sequence(4)
    rng = np.random.default_rng(seed)
    cand = [sum(bits[(k + j) % len(bits)] << j for j in range(4)) % n_f
            for k in range(length)]
    out = [cand[0]]
    for k in range(1, length):
        if abs(cand[k] - out[-1]) >= d_min:
            out.append(cand[k])
        else:
            allowed = [c for c in range(n_f) if abs(c - out[-1]) >= d_min]
            out.append(int(rng.choice(allowed)) if allowed else cand[k])
    return np.array(out, dtype=int)


def hop_frequencies(cfg, n_f=None):
    n = cfg["n_f"] if n_f is None else n_f
    return cfg["f_hop0"] + np.arange(n) * cfg["f_hop_step"]


# --------------------------------------------------------------------------
# 波形
# --------------------------------------------------------------------------
def lfm_waveform(cfg, direction="up"):
    n = int(round(cfg["tp"] * cfg["fs"]))
    t = np.arange(n) / cfg["fs"]
    kp = cfg["bp"] / cfg["tp"]
    if direction == "up":
        return np.exp(1j * 2 * np.pi * (cfg["f_lo"] * t + 0.5 * kp * t * t))
    if direction == "down":
        return np.exp(1j * 2 * np.pi * (cfg["f_hi"] * t - 0.5 * kp * t * t))
    raise ValueError(f"Unknown LFM direction: {direction}")


def tone(cfg, freq, n_samp):
    return np.exp(1j * 2 * np.pi * freq * np.arange(n_samp) / cfg["fs"])


def preamble_length(cfg, r_repeat=None):
    r = cfg["r_repeat"] if r_repeat is None else r_repeat
    return r * (int(round(cfg["tp"] * cfg["fs"])) + int(round(cfg["tgp"] * cfg["fs"])))


def gray_encode(m):
    return m ^ (m >> 1)


def gray_decode(g):
    m = 0
    while g:
        m ^= g
        g >>= 1
    return m


def hop_tone(cfg, base, syms):
    """一个跳频驻留区间：n_sym_hop 个 MFSK 符号共用基准频率 base。

    syms 为该跳内各符号的 MFSK 索引（m），第 j 个符号的频率为
    base + syms[j]·df。每个符号周期 T_s 内发满 t_on 单音，其余为保护间隔。
    慢跳频下跳边界落在符号边界上，故整跳就是若干完整 T_s 的拼接。
    """
    out = []
    for m in syms:
        out.append(tone(cfg, base + m * cfg["df"], cfg["nsamp_on"]))
        out.append(np.zeros(cfg["nsamp_guard"], complex))
    return np.concatenate(out)


def hop_on_seg(rx, s0, cfg):
    """取出第 s0 样点起的一个符号发声段（不含保护间隔），不足则补零。

    两处解调都必须只在 20 ms 发声段上作能量判决：保护间隔内只有噪声，
    计入会把权重漂移掺进包络平均；同时 250 Hz 正好是 1/20 ms 的整数倍，
    截在发声段上才能让 FFT 基线的子频点落在 DFT 栅格上，不加窗也不泄漏。
    一跳含多个符号时，逐符号调用本函数（s0 按 T_s 递增）。
    """
    n_on = cfg["nsamp_on"]
    seg = rx[s0:s0 + n_on]
    if len(seg) < n_on:
        seg = np.concatenate([seg, np.zeros(n_on - len(seg), complex)])
    return seg


def build_frame(bits, pattern, k0, cfg, freqs, r_repeat=None):
    """组帧：正负扫频双 LFM 前导（或 B2 单段上扫频）+ 数据段（无跳频同步字段）。

    第 l 跳的基准频率由固定初态图案给出，即 freqs[pattern[l]]；
    同一跳内各符号按 Gray 映射取 MFSK 索引 m，发送频率为 base + m·df。
    """
    r = cfg["r_repeat"] if r_repeat is None else r_repeat
    p_up = lfm_waveform(cfg, "up")
    p_dn = lfm_waveform(cfg, "down")
    gap = np.zeros(int(round(cfg["tgp"] * cfg["fs"])), complex)
    n_sym = cfg["n_sym_hop"]
    parts = [p_up, gap]
    if r >= 2:
        parts += [p_dn, gap]
    for j in range(cfg["ns"]):
        base = freqs[pattern[(k0 + j) % len(pattern)]]
        parts.append(hop_tone(cfg, base, [0] * n_sym))
    # 数据段：逐符号取 Gray 映射后的 m，按跳分组后整跳生成
    ms = []
    for j in range(cfg["nd"]):
        sym = bits[j * cfg["nbits_hop"]:(j + 1) * cfg["nbits_hop"]]
        ms.append(gray_encode(int("".join(str(b) for b in sym), 2)))
    for hop_i in range(cfg["nd_hop"]):
        base = freqs[pattern[(k0 + cfg["ns"] + hop_i) % len(pattern)]]
        group = ms[hop_i * n_sym:(hop_i + 1) * n_sym]
        group += [0] * (n_sym - len(group))       # 末跳不足则补齐
        parts.append(hop_tone(cfg, base, group))
    return np.concatenate(parts)


# --------------------------------------------------------------------------
# 信道
# --------------------------------------------------------------------------
def _delay(wave, shift):
    """按样点数做时延（线性插值，非整数时延也能处理）。"""
    n = np.arange(len(wave))
    idx = n - shift
    return (np.interp(idx, n, wave.real, left=0.0, right=0.0)
            + 1j * np.interp(idx, n, wave.imag, left=0.0, right=0.0))


def _time_scale(wave, eta, out_len=None):
    """时缩：out[n] = in[n*eta]。eta>1 时波形被压缩（频率升高）。

    用加窗 sinc 做带限插值。直接对复基带做线性插值会在 11 kHz 附近把
    单音功率削掉约一半（插值核的等效低通在载频处衰减严重），使多普勒
    场景被人为压低一个量级的信噪比；加窗 sinc 的等效通带远宽于信号带，
    功率与瞬时频率都能保持。
    """
    n = len(wave)
    m = n if out_len is None else out_len
    idx = np.arange(m) * eta
    i0 = np.floor(idx).astype(np.int64)
    frac = idx - i0
    half = 16
    out = np.zeros(m, complex)
    wsum = np.zeros(m)
    for k in range(-half + 1, half + 1):
        t = frac - k
        # Hann 窗截断的 sinc：兼顾旁瓣抑制与计算量
        w = np.sinc(t) * (0.5 + 0.5 * np.cos(np.pi * np.clip(t / half, -1.0, 1.0)))
        src = np.clip(i0 + k, 0, n - 1)
        out += w * wave[src]
        wsum += w
    return out / np.maximum(wsum, 1e-6)


def apply_channel(wave, cfg, scenario, pattern, k0, freqs, r_repeat=None):
    """按“多径—多普勒时缩—噪声与干扰”的顺序作用（与 3.4 节的场景定义一致）。"""
    sym = SCENARIOS[scenario]
    out = wave
    if "v" in sym:
        # 时缩因子作用于时间轴，等效地抬高所有频率。
        # 时缩会把波形整体压缩，故先按 1/eta 补长再重采样，保持帧长不变，
        # 这样切段位置仍按标称时隙网格给出。
        eta = 1.0 + sym["v"] / SOUND_SPEED
        out = _time_scale(out, eta, out_len=int(round(len(wave) * eta)))
    # 多径：各路径独立时延与幅度（含负号表示相位反转）。
    # 幅度按路径功率和归一，使 Es/N0 的指标在 S1--S4 之间可比。
    alpha = np.asarray(sym["alpha"], float)
    alpha = alpha / math.sqrt(float(np.sum(alpha ** 2)))
    out = sum(a * _delay(out, td * cfg["fs"])
              for a, td in zip(alpha, sym["tau"]))
    if sym["ripple"]:
        # 每个驻留区间只有一个单音，带内起伏等效为逐跳复增益；
        # 前导长度之后的段才属于跳频驻留区间。
        n_hop = cfg["nsamp_hop"]
        n_pre = preamble_length(cfg, r_repeat)
        n_seg = len(out) - n_pre
        for k in range(n_seg // n_hop):
            idx = pattern[(k0 + k) % len(pattern)]
            f = freqs[idx] + 0.5 * (cfg["M"] - 1) * cfg["df"]
            s0 = n_pre + k * n_hop
            out[s0:s0 + n_hop] *= band_response(f)
    return out


def _band_limit(noise, cfg):
    """按图 3.2 的前置放大—滤波，把噪声限制在 9--13 kHz 通带内。

    先补零到两倍长度再滤波、取中段，避免循环卷积把帧尾绕回帧首形成
    虚假相关峰。不做功率归一：前端滤波只削减带外噪声，不改变带内 N0，
    故式 (2-9) 的 Es/N0 口径不变。
    """
    n = len(noise)
    pad = np.zeros(2 * n, complex)
    pad[n // 2:n // 2 + n] = noise
    spec = _fft_mod.fft(pad)
    fr = np.fft.fftfreq(2 * n, 1.0 / cfg["fs"])
    mask = (np.abs(fr) >= cfg["f_lo"]) & (np.abs(fr) <= cfg["f_hi"])
    out = _fft_mod.ifft(spec * mask)
    return out[n // 2:n // 2 + n]


def add_awgn(wave, cfg, esn0_db, rng):
    """按每符号能量归一并按前端通带限带，与式 (2-9) 的 Es/N0 同口径。

    带限不改变带内谱密度，故 Es/N0 的定义与式 (2-9) 一致；这同时对应
    图 3.2 前置滤波的实际作用——带外噪声被滤掉，匹配滤波因此取得
    10lg(fs/(2B)) 量级的处理增益。
    """
    var = cfg["nsamp_on"] / (10.0 ** (esn0_db / 10.0))
    sigma = math.sqrt(var / 2.0)
    white = sigma * (rng.standard_normal(len(wave))
                     + 1j * rng.standard_normal(len(wave)))
    return wave + _band_limit(white, cfg)


def add_jammer(wave, cfg, jsr_db, pattern, k0, freqs, rng, jam_f=None, jam_bw=None):
    """S4：固定的窄带干扰，仅命中与其频带重叠的跳。

    干扰方不知道跳频图案，故只能占据一个固定频带（中心 jam_f、带宽 jam_bw）；
    哪些跳被命中取决于图案把频点落在何处——这正是跳频频率分集的作用。
    B3 取 n_f=1，全部跳都在同一频点上，若该频点落在干扰带内则每跳都被命中。
    """
    n_hop = cfg["nsamp_hop"]
    n_on = cfg["nsamp_on"]
    n_sym = cfg["nsamp_sym"]
    n_pre = preamble_length(cfg)
    n_seg = len(wave) - n_pre
    amp = 10.0 ** (jsr_db / 20.0)
    if jam_f is None:
        jam_f = cfg["f_lo"] + 0.5 * (cfg["f_hi"] - cfg["f_lo"])
    if jam_bw is None:
        jam_bw = cfg["M"] * cfg["df"]
    n_sym_hop = cfg["n_sym_hop"]
    for k in range(n_seg // n_hop):
        f = freqs[pattern[(k0 + k) % len(pattern)]]
        # 干扰带覆盖该跳的子频点族时才算命中（命中则整跳内各符号都叠加）
        if abs(f + 0.5 * (cfg["M"] - 1) * cfg["df"] - jam_f) > jam_bw / 2.0:
            continue
        # 只叠加在发声段：保护间隔内本无信号，干扰方也按同一时隙网格工作
        for j in range(n_sym_hop):
            s0 = n_pre + k * n_hop + j * n_sym
            wave[s0:s0 + n_on] += amp * tone(cfg, jam_f, n_on) \
                * np.exp(1j * rng.uniform(0, 2 * np.pi))
    return wave


# --------------------------------------------------------------------------
# 同步：匹配滤波 + 首达径判据（式 (3-10)(3-13)）
# --------------------------------------------------------------------------
def _first_arrival_peak(rho, gamma, guard):
    """在归一化相关序列上按首达径判据寻找最早的过门限主峰下标。"""
    cand = [i for i in range(0, len(rho) - 1)
            if rho[i] > gamma
            and (i == 0 or rho[i] >= rho[i - 1]) and rho[i] >= rho[i + 1]]
    for i in cand:
        lo = max(0, i - guard)
        if i == lo or rho[i] >= float(np.max(rho[lo:i])):
            return i
    return None


_LFM_FFT_CACHE = {}


def _lfm_fft_conj(cfg, direction, nfft):
    key = (direction, nfft, cfg["tp"], cfg["bp"], cfg["fs"], cfg["f_lo"], cfg["f_hi"])
    got = _LFM_FFT_CACHE.get(key)
    if got is None:
        p = lfm_waveform(cfg, direction)
        got = (float(np.sum(np.abs(p) ** 2)), np.conj(_fft_mod.fft(p, nfft)))
        _LFM_FFT_CACHE[key] = got
    return got


def sync_detect(wave, cfg, sigma2=None, r_repeat=None):
    """正负扫频双 LFM 联合归一化相关与首达径定时（或 B2 单段上扫频）。

    r_repeat >= 2 时并行与上、下扫频参考模板作匹配相关（FFT 等价实现，
    相对误差 < 1e-14），周期对齐构造联合统计量
    rho_joint(tau) = rho_up(tau) + rho_dn(tau + D_pre)；
    锁定粗峰后在 +-T_g 局部窗内分别提取上/下扫频首达峰并取中点，以
    抵消一阶多普勒斜率耦合偏移。
    """
    r = max(int(cfg["r_repeat"] if r_repeat is None else r_repeat), 1)
    if sigma2 is None:
        sigma2 = float(np.mean(np.abs(wave) ** 2))
    denom_base = max(sigma2, 1e-12)
    guard = int(round(cfg["tg"] * cfg["fs"]))

    n_p = int(round(cfg["tp"] * cfg["fs"]))
    n_valid = len(wave) - n_p + 1
    nfft = 1 << (len(wave) + n_p - 2).bit_length()
    spec_w = _fft_mod.fft(wave, nfft)
    e_p, conj_up = _lfm_fft_conj(cfg, "up", nfft)
    corr_up = _fft_mod.ifft(spec_w * conj_up)[:n_valid]
    rho_up = np.abs(corr_up) ** 2 / (denom_base * e_p)
    if r == 1:
        return _first_arrival_peak(rho_up, cfg["gamma_lam"], guard)

    _, conj_dn = _lfm_fft_conj(cfg, "down", nfft)
    corr_dn = _fft_mod.ifft(spec_w * conj_dn)[:n_valid]
    rho_dn = np.abs(corr_dn) ** 2 / (denom_base * e_p)
    period = int(round(cfg["tp"] * cfg["fs"])) + int(round(cfg["tgp"] * cfg["fs"]))
    if period >= len(rho_dn):
        return _first_arrival_peak(rho_up, cfg["gamma_lam"], guard)

    acc = rho_up[:len(rho_up) - period] + rho_dn[period:]
    i_coarse = _first_arrival_peak(acc, cfg["gamma_lam_dual"], guard)
    if i_coarse is None:
        return None

    # 局部 +-T_g 窗内分别精提取上/下扫频首达峰并取中点，抵消一阶多普勒耦合偏置
    lo_u, hi_u = max(0, i_coarse - guard), min(len(rho_up), i_coarse + guard + 1)
    lo_d, hi_d = max(0, i_coarse + period - guard), min(len(rho_dn), i_coarse + period + guard + 1)
    win_u = rho_up[lo_u:hi_u]
    win_d = rho_dn[lo_d:hi_d]
    pk_u = _first_arrival_peak(win_u, 0.35 * float(np.max(win_u)), guard) if len(win_u) > 2 else None
    pk_d = _first_arrival_peak(win_d, 0.35 * float(np.max(win_d)), guard) if len(win_d) > 2 else None
    if pk_u is not None and pk_d is not None:
        tau_u = lo_u + pk_u
        tau_d = (lo_d + pk_d) - period
        return int(round(0.5 * (tau_u + tau_d)))
    if pk_u is not None:
        return lo_u + pk_u
    if pk_d is not None:
        return (lo_d + pk_d) - period
    return i_coarse


# --------------------------------------------------------------------------
# 解调：并行自适应 Notch（式 (3-22)--(3-26)）
# --------------------------------------------------------------------------
_REF_CACHE = {}


def _refs(freq, n, fs):
    """参考序列缓存：同一频点在同一 N_h 下只需算一次，避免重复三角函数。

    返回复指数序列 exp(j*2*pi*f*k/fs)，即正文中 cos/sin 两路正交参考的
    合并写法，一支路的实、虚权值分别对应这两路。
    """
    key = (round(freq, 6), n, fs)
    got = _REF_CACHE.get(key)
    if got is None:
        k = np.arange(n, dtype=float)
        got = np.exp(2j * np.pi * freq * k / fs).tolist()
        if len(_REF_CACHE) > 512:
            _REF_CACHE.clear()
        _REF_CACHE[key] = got
    return got


class NotchBank:
    """并行自适应 Notch 滤波器组，式 (3-22)--(3-26)。

    权值跨跳保持，只在跳边界重配支路频率，与正文“相邻跳的支路频率仅
    整体搬移，权值可跨跳保持并只作微调”的处理一致。

    权值取复数 w_i = u_i + j*v_i，与正文的 cos/sin 两路实权值一一对应：
    复乘 e*conj(r) 的实部更新 u_i、虚部更新 v_i，两者是同一组式 (3-25)
    的展开，故本实现与式 (3-22)--(3-26) 严格等价。若改回只取误差实部
    的实数形式，等于丢掉解析信号的一半，会白白损失约 3 dB。
    """

    def __init__(self, cfg):
        self.cfg = cfg
        self.w = None
        self.pw = None

    def run(self, seg, freqs, record=False, record_y=False):
        cfg = self.cfg
        n = len(seg)
        fs = cfg["fs"]
        nb = len(freqs)
        if self.w is None or nb != len(self.w):
            self.w = [0j] * nb
            self.pw = [1.0] * nb
        refs = [_refs(f, n, fs) for f in freqs]
        w, pw = self.w, self.pw
        mu, lam, eps = cfg["mu"], cfg["lam"], cfg["eps_p"]
        acc = [0.0] * nb
        tr = np.zeros((n, nb)) if record else None
        ys = np.zeros(n, complex) if record_y else None
        i0 = int(round(cfg["warm_frac"] * n))
        segl = seg.tolist()
        for i in range(n):
            r = [refs[b][i] for b in range(nb)]
            y = 0j
            for b in range(nb):
                y += w[b] * r[b]
            er = segl[i] - y
            for b in range(nb):
                c = r[b]
                p = lam * pw[b] + (1.0 - lam) * (c.real * c.real + c.imag * c.imag)
                pw[b] = p
                w[b] += (mu / (p + eps) * er) * c.conjugate()
            if i >= i0:
                for b in range(nb):
                    acc[b] += abs(w[b])
            if record:
                for b in range(nb):
                    tr[i, b] = abs(w[b])
            if record_y:
                ys[i] = y
        env = [a / max(n - i0, 1) for a in acc]
        if record_y:
            return (env, tr, ys) if record else (env, ys)
        return (env, tr) if record else env

    def reset_power(self):
        if self.pw is not None:
            self.pw = [1.0] * len(self.pw)


def hop_envelopes(seg, freqs, cfg, record=False):
    """单跳、冷启动的便捷接口，供单点核查使用。"""
    return NotchBank(cfg).run(seg, freqs, record=record)


def fft_envelopes(seg, freqs, cfg):
    """B1：N_h 点 FFT 在候选频点处取峰。

    候选频点落在 DFT 栅格上（df = 250 Hz 是 20 ms 发声段长度的整数倍），
    故不加窗即可，加窗反而会把相邻支路的能量抹平。
    """
    n = len(seg)
    spec = np.abs(np.fft.fft(seg, n))
    fr = np.fft.fftfreq(n, 1.0 / cfg["fs"])
    return [float(spec[int(np.argmin(np.abs(fr - f)))]) for f in freqs]


# --------------------------------------------------------------------------
# 单帧
# --------------------------------------------------------------------------
def run_frame(esn0_db, scenario, opts, rng, r_repeat=None, n_f=None, hop0=None):
    cfg = CONFIG
    base = cfg["f_hop0"] if hop0 is None else hop0
    freqs = (base + np.arange(cfg["n_f"] if n_f is None else n_f) * cfg["f_hop_step"])
    pattern = hopping_sequence(cfg["ns"] + cfg["nd_hop"] + 8, len(freqs), seed=cfg["seed"])
    k0 = 0

    n_bits = cfg["nd"] * cfg["nbits_hop"]
    tx_bits = rng.integers(0, 2, n_bits)
    tx = build_frame(tx_bits, pattern, k0, cfg, freqs, r_repeat)
    rx = apply_channel(tx, cfg, scenario, pattern, k0, freqs, r_repeat=r_repeat)
    if scenario == "S4":
        rx = add_jammer(rx, cfg, opts.get("jsr_db", 0.0), pattern, k0, freqs, rng,
                        jam_f=JAM_F, jam_bw=JAM_BW)
    # 帧前加一段空闲监听：接收机用它估计噪声底 sigma_n^2
    n_idle = int(round(cfg["t_idle"] * cfg["fs"]))
    rx = np.concatenate([np.zeros(n_idle, complex), rx])
    rx = add_awgn(rx, cfg, esn0_db, rng)

    # 硬件休眠唤醒电路在采样就绪前完成触发，帧内默认无截断；保留可选不确定度接口
    t_wake = 0.0 if opts.get("no_wake_uncertainty") else cfg["t_wake"]
    iw = int(round(rng.uniform(0.0, t_wake) * cfg["fs"])) if t_wake > 0 else 0
    n_p = preamble_length(cfg, r_repeat)
    n_tp = int(round(cfg["tp"] * cfg["fs"]))
    if iw > n_idle + n_p - n_tp:
        return False, 0, 0
    rx_l = rx.copy()
    if iw > 0:
        rx_l[:iw] = 0.0

    tail = rx_l[iw:n_idle]
    if len(tail) >= 64:
        sigma2 = float(np.mean(np.abs(tail) ** 2))
    else:
        win = max(int(round(cfg["tp"] * cfg["fs"] / 8)), 16)
        pwr = np.convolve(np.abs(rx_l) ** 2, np.ones(win) / win, mode="valid")
        sigma2 = max(float(np.percentile(pwr, 5)), 1e-12)

    n_hop = cfg["nsamp_hop"]
    n_sym = cfg["nsamp_sym"]
    if opts.get("ideal_sync"):
        tau_hat = 0
    else:
        peak = sync_detect(rx_l, cfg, sigma2, r_repeat=r_repeat)
        if peak is None:
            return False, 0, 0
        # np.correlate(..., 'valid') 峰值下标即对齐参考波形起始样点
        tau_hat = peak - n_idle

    syn_ok = abs(tau_hat / cfg["fs"]) <= cfg["ts"] / 2.0

    start = n_idle + tau_hat + preamble_length(cfg, r_repeat) + cfg["ns"] * n_hop
    rx_bits = []
    n_sym_hop = cfg["n_sym_hop"]
    for j in range(cfg["nd"]):
        hop_i, sym_i = divmod(j, n_sym_hop)
        s0 = start + hop_i * n_hop + sym_i * n_sym
        seg = hop_on_seg(rx_l, s0, cfg)
        base = freqs[pattern[(k0 + cfg["ns"] + hop_i) % len(pattern)]]
        brs = [base + m * cfg["df"] for m in range(cfg["M"])]
        if opts.get("fft_demod"):
            env = fft_envelopes(seg, brs, cfg)
        else:
            env = hop_envelopes(seg, brs, cfg)
        m_hat = int(np.argmax(env))
        if max(env) <= cfg["gamma_h"]:
            m_hat = 0
        m_hat = gray_decode(m_hat)
        rx_bits += [(m_hat >> (cfg["nbits_hop"] - 1 - b)) & 1
                    for b in range(cfg["nbits_hop"])]
    rx_bits = np.array(rx_bits, dtype=int)
    err = int(np.sum(rx_bits != tx_bits))
    if not syn_ok:
        return False, err, 0
    return True, err, n_bits


def _frame_task(args):
    """蒙特卡洛单帧任务，供进程池调用。

    每帧按帧序号独立重建随机数发生器，并行与串行的结果逐位一致，
    运行帧数改变时也只需重跑受影响的点。
    """
    esn0_db, scenario, opts, fseed, kw = args
    rng = np.random.default_rng(fseed)
    return run_frame(esn0_db, scenario, opts, rng, **kw)


def _n_workers():
    want = CONFIG.get("workers") or 0
    # 留一个核给主进程做统计与绘图
    return max(1, min(want if want > 0 else os.cpu_count() or 1,
                      (os.cpu_count() or 1)))


_POOL = None


def _pool():
    """进程池惰性创建，四幅图共用，避免反复派生进程。"""
    global _POOL
    if _POOL is None:
        n = _n_workers()
        print(f"[sim] multiprocessing pool: {n} workers", flush=True)
        _POOL = mp.Pool(processes=n)
    return _POOL


def run_point(esn0_db, scenario, opts=None, n_frames=None, seed=0, **kw):
    """一点信噪比下的蒙特卡洛统计（多进程并行）。

    同步失败的帧计为 P_syn 失败，但不进入 P_b 的分母——第 3.4 节明确
    误码率与同步成功率分处统计，不能把“未同步”混同为“判错比特”。
    """
    opts = opts or {}
    n_frames = CONFIG["n_frames"] if n_frames is None else n_frames
    base = CONFIG["seed"] + 1000 * seed          # 每个 seed 一段互不重叠的流
    tasks = [(esn0_db, scenario, opts, base + i, kw) for i in range(n_frames)]
    n_syn = n_err = n_bit = n_ok = 0
    for ok, err, nb in _pool().imap(_frame_task, tasks, chunksize=4):
        n_syn += int(ok)
        if nb == 0:
            continue
        n_err += err
        n_bit += nb
        n_ok += int(ok and err == 0)
    return dict(pb=n_err / n_bit if n_bit else float("nan"), psyn=n_syn / n_frames,
                pframe=n_ok / n_frames, n_err=n_err, n_bit=n_bit)


def run_series(sweep, scenario, opts=None, seed=0, tag="", n_frames=None, **kw):
    """沿一个扫变轴逐点运行，并打印逐点进度日志。"""
    pts = [dict(esn0_db=float(x), scenario=scenario, opts=opts, seed=seed,
                n_frames=n_frames, **kw) for x in sweep]
    return run_grid(pts, tag, [f"{x:6.1f}" for x in sweep])


def run_grid(points, tag="", labels=None):
    """逐点运行一组蒙特卡洛点并打印逐点进度日志。

    points 中每项是 run_point 的关键字参数；这样同一条曲线既可以沿信噪比
    扫变，也可以沿干信比扫变（把 JSR 放进 opts）。
    """
    out = []
    n = len(points)
    t_all = time.time()
    for i, pt in enumerate(points):
        lb = labels[i] if labels else str(i + 1)
        t0 = time.time()
        r = run_point(**pt)
        out.append(r)
        print(f"[{tag}] ({i + 1}/{n}) {lb} -> Pb={r['pb']:.3e} "
              f"Psyn={r['psyn']:.3f} Pfrm={r['pframe']:.3f} "
              f"({time.time() - t0:.1f}s, cum {time.time() - t_all:.1f}s)",
              flush=True)
    return out


def theory_ser(esn0_db, M=4):
    """式 (2-9)：非相干正交 MFSK 误符号率。"""
    x = 10.0 ** (esn0_db / 10.0)
    return sum((-1) ** (m + 1) * math.comb(M - 1, m) / (m + 1)
               * math.exp(-m / (m + 1) * x) for m in range(1, M))


def pb_from_ps(ps, M=4):
    """式 (3-12)：Gray 映射下的误符号率折算。"""
    return M / (2.0 * (M - 1)) * ps


def confidence_radius(p, n, z=1.96):
    """式 (3-14) 的置信半径。"""
    p = min(max(p, 1e-12), 1 - 1e-12)
    return z * math.sqrt(p * (1 - p) / max(n, 1))



# --------------------------------------------------------------------------
# 出图
# --------------------------------------------------------------------------
def _log_axis(ax):
    ax.yaxis.set_major_locator(mticker.LogLocator(base=10.0))
    ax.yaxis.set_major_formatter(mticker.FuncFormatter(
        lambda v, _: r"$10^{%d}$" % int(round(math.log10(v)))))
    ax.yaxis.set_minor_formatter(mticker.NullFormatter())


def _plot_pb(ax, x, y, **kw):
    """误码率曲线：跳过无符号判决（同步失败、未过门限）的空点。"""
    xa = np.asarray(x, float)
    ya = np.asarray(y, float)
    ok = np.isfinite(ya) & (ya > 0)
    ax.semilogy(xa[ok], ya[ok], **kw)


C_N = "#1f4e79"     # 本文方案
C_B1 = "#c0504d"    # 频谱解调
C_B2 = "#4f6228"    # 单次前导
C_B0 = "#7f7f7f"    # 理想同步


def _stft_db(x, cfg, nfft, hop, pad=0.0):
    """短时傅里叶变换（仅为出图，不参与指标统计）。

    载频与子频点均远低于 fs/2，且信号带集中在 9--13 kHz，故对复解析信号
    直接取 rfft 即可，无需先搬移载频。返回 (频率/kHz, 时间/ms, 幅度/dB)。
    """
    win = np.hanning(nfft)
    frames = 1 + (len(x) - nfft) // hop
    fr = np.arange(nfft // 2 + 1) * cfg["fs"] / nfft
    keep = (fr >= cfg["f_lo"] - pad) & (fr <= cfg["f_hi"] + pad)
    s = np.empty((int(keep.sum()), frames))
    for j in range(frames):
        seg = x[j * hop:j * hop + nfft] * win
        spec = np.fft.fft(seg)[:nfft // 2 + 1]
        s[:, j] = 20 * np.log10(np.abs(spec[keep]) / nfft + 1e-12)
    # 用窗起点而非窗中心作时间轴，使能量包与真实时隙边界对齐
    t = np.arange(frames) * hop / cfg["fs"] * 1e3
    return fr[keep] / 1e3, t, s


def fig_frame_waveform():
    """图 3.9：仿真生成的一帧 SFH-MFSK 信号的时频与波形（正负扫频双 LFM 前导，无同步字段）。"""
    cfg = CONFIG
    freqs = hop_frequencies(cfg)
    pattern = hopping_sequence(cfg["nd_hop"] + 4, len(freqs), seed=cfg["seed"])
    k0 = 0
    rng = np.random.default_rng(20241203)
    bits = rng.integers(0, 2, cfg["nd"] * cfg["nbits_hop"])
    tx = build_frame(bits, pattern, k0, cfg, freqs)

    n_pre = preamble_length(cfg)
    n_hop = cfg["nsamp_hop"]
    t_pre_end = n_pre / cfg["fs"] * 1e3
    t_end = len(tx) / cfg["fs"] * 1e3

    fig = plt.figure(figsize=(6.6, 4.75))
    gs = fig.add_gridspec(2, 2, height_ratios=[1.25, 1.0], hspace=0.78,
                          wspace=0.30)

    # (a) 整帧时频图：前导上/下扫频双 LFM + 直接进入 20 跳数据段
    ax = fig.add_subplot(gs[0, :])
    fq, tt, s = _stft_db(tx, cfg, 1024, 256, pad=300.0)
    vmax = float(np.percentile(s, 99.9))
    ax.pcolormesh(tt, fq, s, shading="auto", cmap="viridis",
                  vmin=vmax - 55.0, vmax=vmax)
    for f in freqs:
        ax.axhline(f / 1e3, ls=":", color="w", linewidth=0.5, alpha=0.7)
    ax.axvline(t_pre_end, ls="--", color="w", linewidth=0.8, alpha=0.9)
    for lab, a, b in (("双 LFM 前导（264 ms）", 0.0, t_pre_end),
                      ("数据段：20 跳 / 40 符号（1200 ms）", t_pre_end, t_end)):
        x0, x1 = a / t_end, b / t_end
        ax.add_patch(plt.Rectangle((x0, 1.05), x1 - x0, 0.11,
                                   transform=ax.transAxes, facecolor="w",
                                   edgecolor="k", linewidth=0.5, clip_on=False))
        ax.text(0.5 * (x0 + x1), 1.105, lab, transform=ax.transAxes,
                ha="center", va="center", fontsize=5.8, color="k",
                clip_on=False)
    ax.set_xlim(0, t_end)
    ax.set_ylim(cfg["f_lo"] / 1e3 - 0.3, cfg["f_hi"] / 1e3 + 0.3)
    ax.set_xlabel("时间 / ms", fontsize=8)
    ax.set_ylabel("频率 / kHz", fontsize=8)
    ax.text(0.5, -0.36, "(a) 整帧时频图（白点线为跳频基准，虚线为前导与数据边界）", transform=ax.transAxes, ha="center", va="top", fontsize=9)
    ax.tick_params(labelsize=7.5)

    # (b) 前导的瞬时频率：先上扫频、再下扫频
    ax = fig.add_subplot(gs[1, 0])
    seg = tx[:n_pre]
    inst = np.angle(seg[1:] * np.conj(seg[:-1])) * cfg["fs"] / (2 * np.pi) / 1e3
    mask = (np.abs(seg[:-1]) > 0.5) & (np.abs(seg[1:]) > 0.5)
    inst = np.where(mask, inst, np.nan)
    t_seg = (np.arange(len(inst)) + 0.5) / cfg["fs"] * 1e3
    ax.plot(t_seg, inst, color=C_N, linewidth=0.75)
    for k in range(2):
        s0 = (k * (cfg["tp"] + cfg["tgp"]) + cfg["tp"]) * 1e3
        ax.axvspan(s0, s0 + cfg["tgp"] * 1e3, color="k", alpha=0.14)
    ax.text(64, 9.20, "上扫频\n($9{\\to}13$ kHz)", ha="center", va="bottom",
            fontsize=6.2, color=C_N)
    ax.text(196, 9.20, "下扫频\n($13{\\to}9$ kHz)", ha="center", va="bottom",
            fontsize=6.2, color=C_N)
    ax.set_xlim(0, n_pre / cfg["fs"] * 1e3)
    ax.set_ylim(8.7, 13.5)
    ax.set_xlabel("时间 / ms", fontsize=8)
    ax.set_ylabel("瞬时频率 / kHz", fontsize=8)
    ax.text(0.5, -0.46, "(b) 前导：正负扫频双 LFM", transform=ax.transAxes, ha="center", va="top", fontsize=9)
    ax.tick_params(labelsize=7.5)

    # (c) 数据段前 4 跳/8 符号放大
    ax = fig.add_subplot(gs[1, 1])
    s0 = n_pre + cfg["ns"] * n_hop
    n_show_hop = 4
    n_sym = cfg["nsamp_sym"]
    fq, tt, s = _stft_db(tx[s0:s0 + n_show_hop * n_hop], cfg, 1024, 64, pad=300.0)
    vmax = float(np.percentile(s, 99.9))
    ax.pcolormesh(tt, fq, s, shading="auto", cmap="viridis",
                  vmin=vmax - 55.0, vmax=vmax)
    for f in freqs:
        ax.axhline(f / 1e3, ls=":", color="w", linewidth=0.5, alpha=0.7)
    for j in range(2 * n_show_hop + 1):
        bold = (j % cfg["n_sym_hop"] == 0)
        ax.axvline(j * n_sym / cfg["fs"] * 1e3, ls="--", color="w",
                   linewidth=1.0 if bold else 0.4, alpha=0.9 if bold else 0.5)
    ax.set_ylim(cfg["f_lo"] / 1e3 - 0.3, cfg["f_hi"] / 1e3 + 0.4)
    ax.set_xlabel("数据段内时间 / ms", fontsize=8)
    ax.set_ylabel("频率 / kHz", fontsize=8)
    ax.text(0.5, -0.46, "(c) 数据段 4 跳/8 符号放大（粗虚线为跳边界）", transform=ax.transAxes, ha="center", va="top", fontsize=9)
    ax.tick_params(labelsize=7.5)

    fig.subplots_adjust(left=0.09, right=0.98, top=0.92, bottom=0.14)
    fig.savefig(os.path.join(FIGDIR, "sim_sfh_frame.pdf"))
    plt.close(fig)
    return dict(n_pre_ms=t_pre_end, t_end_ms=t_end,
                n_hops=cfg["ns"] + cfg["nd_hop"], n_sym_hop=cfg["n_sym_hop"],
                hop_bases=[float(f) for f in freqs],
                data_pattern=[int(x) for x in pattern[cfg["ns"]:cfg["ns"] + 8]])


def fig_calibration():
    """图 3.10：S1 校验与 Notch 支路包络收敛。"""
    esn0 = np.arange(0, 22, 2.0)
    th = [pb_from_ps(theory_ser(x)) for x in esn0]
    s1 = run_series(esn0, "S1", seed=1, tag="3.10 校准/Notch")
    b0 = run_series(esn0, "S1", {"ideal_sync": True}, seed=12, tag="3.10 校准/理想同步")
    b1 = run_series(esn0, "S1", {"fft_demod": True}, seed=2, tag="3.10 校准/FFT")

    fig, axes = plt.subplots(1, 2, figsize=(6.6, 2.7))
    ax = axes[0]
    ax.semilogy(esn0, th, "k-", linewidth=1.2, label="式 (2-9) 理论")
    _plot_pb(ax, esn0, [x["pb"] for x in s1], marker="o", ls="-", color=C_N,
             label="并行 Notch")
    _plot_pb(ax, esn0, [x["pb"] for x in b0], marker="^", ls=":", color=C_B0,
             label="理想同步对照组")
    _plot_pb(ax, esn0, [x["pb"] for x in b1], marker="s", ls="--", color=C_B1,
             label="FFT 取峰（B1）")
    ax.set_xlabel(r"$E_s/N_0$ / dB")
    ax.set_ylabel("误比特率 $P_b$")
    ax.text(0.5, -0.25, "(a) S1 场景的解调校验", transform=ax.transAxes, ha="center", va="top", fontsize=9)
    ax.set_ylim(1e-4, 0.8)
    ax.legend(fontsize=7.0, loc="lower left")
    _log_axis(ax)

    # (b) 正确支路（确定发送 m=0 符号）与非激活支路的权值包络收敛
    ax = axes[1]
    cfg = CONFIG
    freqs = hop_frequencies(cfg)
    base = freqs[0]
    brs = [base + m * cfg["df"] for m in range(cfg["M"])]
    ks = np.arange(cfg["nsamp_on"])
    n_show = 4 * int(round(1.0 / cfg["mu"]))
    n_show = min(n_show, cfg["nsamp_on"])
    clean_sym = tone(cfg, base, cfg["nsamp_on"])
    for esn0_db, ls, a in ((6.0, ":", 0.9), (18.0, "-", 1.0)):
        rx = add_awgn(clean_sym, cfg, esn0_db, np.random.default_rng(11))
        _, tr = hop_envelopes(rx, brs, cfg, record=True)
        ax.plot(ks[:n_show], tr[:n_show, 0], ls, color=C_N, linewidth=a,
                label=r"$H_0$，$E_s/N_0=%g$ dB" % esn0_db)
        for b in range(1, cfg["M"]):
            ax.plot(ks[:n_show], tr[:n_show, b], ls, color="#b0b0b0", linewidth=0.6,
                    label="其余支路" if (b == 1 and esn0_db == 18.0) else None)
    ax.set_xlabel("符号内样点序号 $k$")
    ax.set_ylabel(r"支路包络 $H_i(k)$")
    ax.text(0.5, -0.25, "(b) 权值收敛与支路分辨", transform=ax.transAxes, ha="center", va="top", fontsize=9)
    ax.set_xlim(0, n_show)
    ax.set_ylim(0, 1.65)
    ax.legend(fontsize=7.0, loc="upper left", ncol=1)
    fig.tight_layout(pad=0.4)
    fig.savefig(os.path.join(FIGDIR, "sim_sfh_calibration.pdf"))
    plt.close(fig)
    return dict(esn0=esn0.tolist(), theory=th,
                s1=[x["pb"] for x in s1], b0=[x["pb"] for x in b0],
                b1=[x["pb"] for x in b1], psyn=[x["psyn"] for x in s1])


def fig_channel():
    """图 3.12：S1/S2/S3 的误码率与频偏引起的支路泄漏。"""
    esn0 = np.arange(0, 22, 2.0)
    res = {sc: run_series(esn0, sc, seed=3, tag=f"3.12 {sc}")
           for sc in ("S1", "S2", "S3")}

    fig, axes = plt.subplots(1, 2, figsize=(6.6, 2.7))
    ax = axes[0]
    ax.semilogy(esn0, [pb_from_ps(theory_ser(x)) for x in esn0], "k-",
                linewidth=1.2, label="式 (2-9) 理论")
    for sc, c, mk, lb in (("S1", C_N, "o", "S1 仅噪声"),
                          ("S2", C_B1, "s", "S2 加多径"),
                          ("S3", C_B2, "^", "S3 再加时缩")):
        _plot_pb(ax, esn0, [x["pb"] for x in res[sc]], marker=mk, ls="-",
                 color=c, label=lb)
    ax.set_xlabel(r"$E_s/N_0$ / dB")
    ax.set_ylabel("误比特率 $P_b$")
    ax.text(0.5, -0.25, "(a) 四级场景逐级叠加", transform=ax.transAxes, ha="center", va="top", fontsize=9)
    ax.set_ylim(1e-4, 0.8)
    ax.legend(fontsize=7.5, loc="lower left")
    _log_axis(ax)

    # (b) 残余频偏对正确支路能量占比的影响
    ax = axes[1]
    cfg = CONFIG
    freqs = hop_frequencies(cfg)
    n_hop = cfg["nsamp_hop"]
    base = freqs[2]
    brs = [base + m * cfg["df"] for m in range(cfg["M"])]
    offs = np.arange(0, 301, 10)
    leak = []
    for off in offs:
        seg = np.concatenate([tone(cfg, base + off, cfg["nsamp_on"]),
                              np.zeros(cfg["nsamp_guard"], complex)])
        seg = add_awgn(seg, cfg, 30.0, np.random.default_rng(5))
        env = hop_envelopes(seg, brs, cfg)
        leak.append(env[0] / max(max(env), 1e-12))
    ax.plot(offs, leak, "o-", color=C_N, markersize=2.6)
    ax.axvline(cfg["df"] / 2.0, ls=":", color=C_B1, linewidth=1.0)
    ax.annotate(r"$\Delta f/2$", xy=(cfg["df"] / 2.0, 0.48),
                xytext=(cfg["df"] / 2.0 - 52, 0.44), fontsize=7.5,
                color=C_B1, arrowprops=dict(arrowstyle="-", color=C_B1,
                                            linewidth=0.6))
    ax.set_xlabel("残余频偏 / Hz")
    ax.set_ylabel("正确支路能量占比")
    ax.text(0.5, -0.25, "(b) 频偏引起的支路泄漏", transform=ax.transAxes, ha="center", va="top", fontsize=9)
    ax.set_ylim(0, 1.02)
    fig.tight_layout(pad=0.4)
    fig.savefig(os.path.join(FIGDIR, "sim_sfh_channel.pdf"))
    plt.close(fig)
    return dict(esn0=esn0.tolist(),
                pb={k: [x["pb"] for x in v] for k, v in res.items()},
                offs=offs.tolist(), leak=leak,
                psyn={k: [x["psyn"] for x in v] for k, v in res.items()})


def fig_jamming():
    """图 3.13：S4 下跳频与固定载频的抗干扰对比。

    B3 取 N_f=1，且把该唯一频点放在干扰带内（干扰方自然会挑对它最有力的
    驻留频点），这才是“无频率分集”的真实最坏情形。N_f=2 居中，用来显示
    频率分集的作用随可用频点数单调变化。
    """
    jsr = np.arange(-10, 31, 5)
    esn0_fix = 16.0
    lbl = [f"{j:4d} dB" for j in jsr]
    hop = run_grid([dict(esn0_db=esn0_fix, scenario="S4", opts={"jsr_db": float(j)},
                         seed=4) for j in jsr],
                   tag="3.9 跳频 N_f=4", labels=lbl)
    half = run_grid([dict(esn0_db=esn0_fix, scenario="S4", opts={"jsr_db": float(j)},
                          hop0=JAM_F, n_f=2, seed=7) for j in jsr],
                    tag="3.9 跳频 N_f=2", labels=lbl)
    fix = run_grid([dict(esn0_db=esn0_fix, scenario="S4",
                         opts={"jsr_db": float(j), "fixed_carrier": True},
                         hop0=JAM_F, n_f=1, seed=5) for j in jsr],
                   tag="3.9 固定载频 B3", labels=lbl)

    fig, axes = plt.subplots(1, 2, figsize=(6.6, 2.7))
    ax = axes[0]
    _plot_pb(ax, jsr, [x["pb"] for x in hop], marker="o", ls="-", color=C_N,
             label=r"跳频 $N_f=4$")
    _plot_pb(ax, jsr, [x["pb"] for x in half], marker="^", ls="-.", color=C_B2,
             label=r"跳频 $N_f=2$")
    _plot_pb(ax, jsr, [x["pb"] for x in fix], marker="s", ls="--", color=C_B1,
             label="固定载频（B3）")
    ax.set_xlabel("干信比 JSR / dB")
    ax.set_ylabel("误比特率 $P_b$")
    ax.text(0.5, -0.25, "(a) 误比特率", transform=ax.transAxes, ha="center", va="top", fontsize=9)
    ax.legend(fontsize=7.5, loc="lower right")
    ax.set_ylim(1e-3, 1.0)
    _log_axis(ax)

    ax = axes[1]
    ax.plot(jsr, [x["pframe"] for x in hop], "o-", color=C_N, label=r"跳频 $N_f=4$")
    ax.plot(jsr, [x["pframe"] for x in half], "^-.", color=C_B2, label=r"跳频 $N_f=2$")
    ax.plot(jsr, [x["pframe"] for x in fix], "s--", color=C_B1, label="固定载频（B3）")
    ax.set_xlabel("干信比 JSR / dB")
    ax.set_ylabel(r"完整帧成功率 $P_{\mathrm{frame}}$")
    ax.text(0.5, -0.25, "(b) 完整帧成功率", transform=ax.transAxes, ha="center", va="top", fontsize=9)
    ax.set_ylim(-0.03, 1.03)
    ax.legend(fontsize=7.5, loc="upper right")
    fig.tight_layout(pad=0.4)
    fig.savefig(os.path.join(FIGDIR, "sim_sfh_jamming.pdf"))
    plt.close(fig)
    return dict(jsr=jsr.tolist(), esn0=esn0_fix,
                pb_hop=[x["pb"] for x in hop], pb_fix=[x["pb"] for x in fix],
                pb_half=[x["pb"] for x in half],
                pf_hop=[x["pframe"] for x in hop], pf_fix=[x["pframe"] for x in fix],
                pf_half=[x["pframe"] for x in half])


def fig_ablation():
    """图 3.13：四组对照的消融（含误比特率、同步成功率与完整帧成功率三子图）。"""
    esn0 = np.arange(0, 22, 2.0)
    base = run_series(esn0, "S3", seed=6, tag="3.13 本文方案")
    b0 = run_series(esn0, "S3", {"ideal_sync": True}, seed=7, tag="3.13 B0 理想同步")
    b1 = run_series(esn0, "S3", {"fft_demod": True}, seed=8, tag="3.13 B1 频谱解调")
    b2 = run_series(esn0, "S3", seed=9, tag="3.13 B2 单段前导", r_repeat=1)

    fig, axes = plt.subplots(1, 3, figsize=(6.9, 2.45))
    ax = axes[0]
    _plot_pb(ax, esn0, [x["pb"] for x in base], marker="o", ls="-", color=C_N,
             label="本文方案")
    _plot_pb(ax, esn0, [x["pb"] for x in b0], marker="^", ls=":", color=C_B0,
             label="B0 理想同步")
    _plot_pb(ax, esn0, [x["pb"] for x in b1], marker="s", ls="--", color=C_B1,
             label="B1 频谱解调")
    _plot_pb(ax, esn0, [x["pb"] for x in b2], marker="d", ls="-.", color=C_B2,
             label="B2 单段前导")
    ax.set_xlabel(r"$E_s/N_0$ / dB", fontsize=8)
    ax.set_ylabel("误比特率 $P_b$", fontsize=8)
    ax.text(0.5, -0.28, "(a) 误比特率消融", transform=ax.transAxes, ha="center", va="top", fontsize=9)
    ax.set_ylim(1e-4, 0.8)
    ax.legend(fontsize=6.2, loc="lower left")
    ax.tick_params(labelsize=7.5)
    _log_axis(ax)

    ax = axes[1]
    ax.plot(esn0, [x["psyn"] for x in base], "o-", color=C_N,
            label="双 LFM 联合（本文）")
    ax.plot(esn0, [x["psyn"] for x in b2], "d--", color=C_B2,
            label="单段上扫频（B2）")
    ax.set_xlabel(r"$E_s/N_0$ / dB", fontsize=8)
    ax.set_ylabel(r"同步成功率 $P_{\mathrm{syn}}$", fontsize=8)
    ax.text(0.5, -0.28, "(b) 同步成功率", transform=ax.transAxes, ha="center", va="top", fontsize=9)
    ax.set_ylim(-0.03, 1.03)
    ax.legend(fontsize=6.2, loc="lower right")
    ax.tick_params(labelsize=7.5)

    ax = axes[2]
    ax.plot(esn0, [x["pframe"] for x in base], "o-", color=C_N, label="本文方案")
    ax.plot(esn0, [x["pframe"] for x in b0], "^:", color=C_B0, label="B0 理想同步")
    ax.plot(esn0, [x["pframe"] for x in b1], "s--", color=C_B1, label="B1 频谱解调")
    ax.plot(esn0, [x["pframe"] for x in b2], "d-.", color=C_B2, label="B2 单段前导")
    ax.set_xlabel(r"$E_s/N_0$ / dB", fontsize=8)
    ax.set_ylabel(r"完整帧成功率 $P_{\mathrm{frame}}$", fontsize=8)
    ax.text(0.5, -0.28, "(c) 完整帧成功率", transform=ax.transAxes, ha="center", va="top", fontsize=9)
    ax.set_ylim(-0.03, 1.03)
    ax.legend(fontsize=6.2, loc="upper left")
    ax.tick_params(labelsize=7.5)

    fig.tight_layout(pad=0.35)
    fig.savefig(os.path.join(FIGDIR, "sim_sfh_ablation.pdf"))
    plt.close(fig)
    return dict(esn0=esn0.tolist(),
                pb={"S": [x["pb"] for x in base], "B0": [x["pb"] for x in b0],
                    "B1": [x["pb"] for x in b1], "B2": [x["pb"] for x in b2]},
                psyn={"S": [x["psyn"] for x in base], "B2": [x["psyn"] for x in b2]},
                pframe={"S": [x["pframe"] for x in base], "B0": [x["pframe"] for x in b0],
                        "B1": [x["pframe"] for x in b1], "B2": [x["pframe"] for x in b2]})


def fig_notch():
    """图 3.8：并行四通道 Notch 滤波器对 9/10/11/12 kHz 子频点的提取。

    四路支路的参考频率取频点表 f_h + m·df（m = 0..3），输入为四个子频点
    按 30 ms 符号周期依次出现（20 ms 发声 + 10 ms 保护）的合成波，并叠加
    通带白噪声。取 Es/N0 = 20 dB，使单符号内的包络判决余量接近实测可用
    区间。左列给出时域的输入、本级重构输出 y(k) 与公共残差 e(k)，右列给出
    频谱，用于对照支路是否只保留该通道的子频点；下排给出逐路包络与各符号
    的四路判决量，说明判决依据的是“正确支路显著高于其余三路”。
    """
    cfg = CONFIG
    base = cfg["f_hop0"]
    brs = [base + m * cfg["df"] for m in range(cfg["M"])]
    n_on, n_sym = cfg["nsamp_on"], cfg["nsamp_sym"]
    esn0_db = 20.0
    rng = np.random.default_rng(20241130)

    # 合成输入：一连 4 个符号，每符号一个子频点；慢跳频下一跳两符号，
    # 故取两跳（共 4 符号）以覆盖 M=4 的全部子频点。
    d = np.concatenate([hop_tone(cfg, cfg["f_hop0"], [0, 1]),
                        hop_tone(cfg, cfg["f_hop0"], [2, 3])])
    d = add_awgn(d, cfg, esn0_db, rng)

    n = len(d)
    t_ms = np.arange(n) / cfg["fs"] * 1e3
    seg_lim = np.array([0.0, n / cfg["fs"] * 1e3])

    fig, axes = plt.subplots(2, 2, figsize=(6.6, 4.55))

    # 四路并联一次跑完，得到 y(k) 与各路包络；再逐符号跑一次取判决量
    bank = NotchBank(cfg)
    env, tr, y_all = bank.run(d, brs, record=True, record_y=True)
    e_all = d - y_all
    env_sym = []
    for m in range(cfg["M"]):
        env_sym.append(NotchBank(cfg).run(d[m * n_sym:m * n_sym + n_on], brs))

    ax = axes[0][0]
    ax.plot(t_ms, d.real, color="#b0b0b0", linewidth=0.4, label="输入 $d(k)$")
    ax.plot(t_ms, y_all.real, color=C_N, linewidth=0.9, label="输出 $y(k)$")
    ax.plot(t_ms, e_all.real, color=C_B1, linewidth=0.5, label="残差 $e(k)$")
    ax.set_xlim(seg_lim)
    ax.set_xlabel("时间 / ms", fontsize=8)
    ax.set_ylabel("幅度", fontsize=8)
    ax.text(0.5, -0.40, r"(a) 时域（$E_s/N_0=%g$ dB）" % esn0_db, transform=ax.transAxes, ha="center", va="top", fontsize=9)
    ax.legend(fontsize=6.2, ncol=3, loc="lower center")
    ax.tick_params(labelsize=7.5)

    ax = axes[0][1]
    fq = np.fft.rfftfreq(n, 1.0 / cfg["fs"]) / 1e3
    ax.plot(fq, 20 * np.log10(np.abs(np.fft.rfft(d.real)) / n + 1e-12),
            color="#b0b0b0", linewidth=0.6, label="输入 $d(k)$")
    ax.plot(fq, 20 * np.log10(np.abs(np.fft.rfft(y_all.real)) / n + 1e-12),
            color=C_N, linewidth=0.9, label="输出 $y(k)$")
    ax.plot(fq, 20 * np.log10(np.abs(np.fft.rfft(e_all.real)) / n + 1e-12),
            color=C_B1, linewidth=0.6, label="残差 $e(k)$")
    for f in brs:
        ax.axvline(f / 1e3, ls=":", color="k", linewidth=0.6)
    ax.set_xlim(8.0, 13.5)
    ax.set_ylim(-88, 30)
    ax.set_yticks([-80, -60, -40, -20, 0])
    ax.set_xlabel("频率 / kHz", fontsize=8)
    ax.set_ylabel("幅度 / dB", fontsize=8)
    ax.text(0.5, -0.40, "(b) 频域：四路子频点的保留", transform=ax.transAxes, ha="center", va="top", fontsize=9)
    ax.legend(fontsize=6.2, ncol=3, loc="upper center", framealpha=0.92,
              handlelength=1.4, columnspacing=1.0, borderpad=0.3)
    ax.tick_params(labelsize=7.5)

    # 下排：各支路包络随时间的变化，显示判决所依据的支路分辨
    ax = axes[1][0]
    for m in range(cfg["M"]):
        ax.plot(t_ms, tr[:, m], linewidth=0.8,
                label=r"$H_%d$（%g kHz）" % (m + 1, brs[m] / 1e3))
    for m in range(cfg["M"]):
        ax.axvspan(m * n_sym / cfg["fs"] * 1e3,
                   (m * n_sym + n_on) / cfg["fs"] * 1e3, color="k", alpha=0.05)
    ax.set_xlim(seg_lim)
    ax.set_ylim(0, 1.95)
    ax.set_xlabel("时间 / ms", fontsize=8)
    ax.set_ylabel(r"支路包络 $H_i(k)$", fontsize=8)
    ax.text(0.5, -0.40, "(c) 四路支路包络（阴影为发声段）", transform=ax.transAxes, ha="center", va="top", fontsize=9)
    ax.legend(fontsize=6.2, ncol=2, loc="upper left", framealpha=0.92)
    ax.tick_params(labelsize=7.5)

    # 每个符号的正确支路应为其自身子频点
    ax = axes[1][1]
    w = 0.8 / cfg["M"]
    for m in range(cfg["M"]):
        xs = np.arange(cfg["M"]) + (m - (cfg["M"] - 1) / 2.0) * w
        ax.bar(xs, env_sym[m], width=w, label=r"符号 $m=%d$" % m)
    ax.set_xticks(range(cfg["M"]))
    ax.set_xticklabels(["%g" % (f / 1e3) for f in brs], fontsize=7.5)
    ax.set_xlabel("子频点 / kHz", fontsize=8)
    ax.set_ylabel(r"$\bar H_i$", fontsize=8)
    ax.text(0.5, -0.40, "(d) 各符号的四路判决量", transform=ax.transAxes, ha="center", va="top", fontsize=9)
    ax.legend(fontsize=6.2, ncol=2)
    ax.tick_params(labelsize=7.5)

    fig.tight_layout(pad=0.4, h_pad=2.2)
    fig.savefig(os.path.join(FIGDIR, "sim_sfh_notch.pdf"))
    plt.close(fig)
    return dict(esn0=esn0_db, brs=list(brs),
                env_sym=[[float(x) for x in e] for e in env_sym],
                decide=[int(np.argmax(e)) for e in env_sym])


def report(out):
    """把正文要引用的数值打印出来，便于逐条核对，不写入正文。"""
    fw = out["frame_waveform"]
    print("\n--- 图 3.9 帧结构 ---")
    print(f"  前导 {fw['n_pre_ms']:.0f} ms / 帧尾 {fw['t_end_ms']:.0f} ms，"
          f"共 {fw['n_hops']} 跳（每跳 {fw['n_sym_hop']} 符号）")
    print(f"  跳频点表 {fw['hop_bases']} Hz，数据段前 8 跳图案索引 "
          f"{fw['data_pattern']}")
    cal = out["calibration"]
    print("\n--- 图 3.10(a) S1 校验（Pb & Psyn）---")
    for x, t, s1, b0, b1, ps in zip(cal["esn0"], cal["theory"], cal["s1"],
                                    cal["b0"], cal["b1"], cal["psyn"]):
        print(f"  {x:5.1f} dB  理论={t:.4e}  Notch={s1:.4e}  B0={b0:.4e}  FFT={b1:.4e}  Psyn={ps:.2f}")
    ch = out["channel"]
    print("\n--- 图 3.11(a) S1/S2/S3（Pb & Psyn）---")
    for i, x in enumerate(ch["esn0"]):
        print(f"  {x:5.1f} dB  S1={ch['pb']['S1'][i]:.4e} (Psyn={ch['psyn']['S1'][i]:.2f}) "
              f"S2={ch['pb']['S2'][i]:.4e} (Psyn={ch['psyn']['S2'][i]:.2f}) "
              f"S3={ch['pb']['S3'][i]:.4e} (Psyn={ch['psyn']['S3'][i]:.2f})")
    print("\n--- 图 3.11(b) 频偏泄漏 ---")
    for o, l in zip(ch["offs"][::5], ch["leak"][::5]):
        print(f"  偏 {o:4d} Hz  占比 {l:.3f}")
    jm = out["jamming"]
    print(f"\n--- 图 3.12 JSR 扫变（S4，Es/N0={jm['esn0']:g} dB）---")
    for i, j in enumerate(jm["jsr"]):
        print(f"  {j:4d} dB  Pb 跳频4={jm['pb_hop'][i]:.4e} 跳频2={jm['pb_half'][i]:.4e} "
              f"固定={jm['pb_fix'][i]:.4e}  Pframe 跳频4={jm['pf_hop'][i]:.3f} "
              f"跳频2={jm['pf_half'][i]:.3f} 固定={jm['pf_fix'][i]:.3f}")
    ab = out["ablation"]
    print("\n--- 图 3.13 消融（S3）---")
    for i, x in enumerate(ab["esn0"]):
        print(f"  {x:5.1f} dB  Pb: S={ab['pb']['S'][i]:.4e} B0={ab['pb']['B0'][i]:.4e} "
              f"B1={ab['pb']['B1'][i]:.4e} B2={ab['pb']['B2'][i]:.4e} | "
              f"Psyn: S={ab['psyn']['S'][i]:.2f} B2={ab['psyn']['B2'][i]:.2f} | "
              f"Pfrm: S={ab['pframe']['S'][i]:.2f} B0={ab['pframe']['B0'][i]:.2f} "
              f"B1={ab['pframe']['B1'][i]:.2f} B2={ab['pframe']['B2'][i]:.2f}")


def main(only=None):
    os.makedirs(FIGDIR, exist_ok=True)
    print(f"[sim] N_fr={CONFIG['n_frames']} 帧/点，"
          f"{_n_workers()} 进程并行", flush=True)
    tasks = (("frame_waveform", fig_frame_waveform),
             ("notch", fig_notch), ("calibration", fig_calibration),
             ("channel", fig_channel),
             ("jamming", fig_jamming), ("ablation", fig_ablation))
    out = {}
    t_all = time.time()
    for name, fn in tasks:
        if only and name not in only:
            continue
        print(f"\n[sim] ===== {name} 开始 =====", flush=True)
        t0 = time.time()
        out[name] = fn()
        print(f"[sim] ===== {name} 完成，用时 {time.time() - t0:.1f}s =====",
              flush=True)
    if len(out) == len(tasks):
        report(out)
    else:
        import json
        print("\n[sim] 部分完成结果摘要:", flush=True)
        for k, v in out.items():
            print(f"  [{k}] {json.dumps(v, ensure_ascii=False)}")
    print(f"\n[sim] 全部完成，总用时 {time.time() - t_all:.1f}s", flush=True)


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser(description="第 3 章 SFH-MFSK 通信仿真")
    ap.add_argument("-j", "--workers", type=int, default=0,
                    help="并行进程数，0 表示自动取 CPU 核数")
    ap.add_argument("-n", "--frames", type=int, default=0,
                    help="每点蒙特卡洛帧数，0 表示用 CONFIG['n_frames']")
    ap.add_argument("--only", type=str, default="",
                    help="仅运行逗号分隔的图组，例如 jamming,ablation")
    args = ap.parse_args()
    if args.workers:
        CONFIG["workers"] = args.workers
    if args.frames:
        CONFIG["n_frames"] = args.frames
    only_set = {s.strip() for s in args.only.split(",") if s.strip()} if args.only else None
    try:
        main(only=only_set)
    finally:
        if _POOL is not None:
            _POOL.close()
            _POOL.join()







