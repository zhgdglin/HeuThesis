"""绘制第 5 章水下机模拟前端（前置放大与四阶带通滤波）及硬件休眠唤醒电路原理图。
不限定具体芯片型号，采用通用运放/模拟开关/二极管/阻容符号与标准 GB/IEC 拓扑绘制。
"""

import pathlib
import matplotlib.pyplot as plt
import matplotlib.patches as patches

ROOT = pathlib.Path(__file__).resolve().parents[2]
OUTDIR = ROOT / "figures" / "chap05fig"
OUTDIR.mkdir(parents=True, exist_ok=True)

plt.rcParams.update({
    "font.family": "serif",
    "font.serif": ["SimSun", "Times New Roman", "DejaVu Serif"],
    "mathtext.fontset": "stix",
    "axes.unicode_minus": False,
    "pdf.fonttype": 42,
    "ps.fonttype": 42,
})

C_WIRE = "#1f2d3d"
C_COMP = "#111111"
C_BOX = "#6c7a89"
C_FILL = "#f7f9fb"
C_ACCENT = "#1f4e79"
C_NOTE = "#34495e"


def new_canvas(w_in: float, h_in: float, xlim: tuple, ylim: tuple):
    fig, ax = plt.subplots(figsize=(w_in, h_in), dpi=300)
    ax.set_xlim(*xlim)
    ax.set_ylim(*ylim)
    ax.set_aspect("equal")
    ax.axis("off")
    return fig, ax


def wire(ax, pts, lw=1.0, color=C_WIRE, ls="-", zorder=2):
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    ax.plot(xs, ys, color=color, lw=lw, ls=ls, solid_capstyle="round", solid_joinstyle="round", zorder=zorder)


def dot(ax, x, y, r=0.055, color=C_WIRE):
    ax.add_patch(patches.Circle((x, y), r, facecolor=color, edgecolor=color, zorder=5))


def term(ax, x, y, r=0.075, label=None, pos="left", dx=0.14, dy=0.0, fontsize=8.5, ha=None, va="center"):
    ax.add_patch(patches.Circle((x, y), r, facecolor="white", edgecolor=C_ACCENT, lw=1.1, zorder=6))
    if label:
        if ha is None:
            ha = "right" if pos == "left" else ("left" if pos == "right" else "center")
        ox = -dx if pos == "left" else (dx if pos == "right" else 0.0)
        oy = dy
        ax.text(x + ox, y + oy, label, fontsize=fontsize, color=C_ACCENT, fontweight="bold", ha=ha, va=va, zorder=7)


def gnd(ax, x, y):
    wire(ax, [(x, y), (x, y - 0.16)])
    wire(ax, [(x - 0.18, y - 0.16), (x + 0.18, y - 0.16)], lw=1.1)
    wire(ax, [(x - 0.11, y - 0.23), (x + 0.11, y - 0.23)], lw=1.0)
    wire(ax, [(x - 0.05, y - 0.30), (x + 0.05, y - 0.30)], lw=0.9)


def rail(ax, x, y, label=r"$V_{\mathrm{ref}}$", up=True, fontsize=8.0):
    s = 1 if up else -1
    wire(ax, [(x, y), (x, y + s * 0.20)])
    wire(ax, [(x - 0.15, y + s * 0.20), (x + 0.15, y + s * 0.20)], lw=1.2, color=C_ACCENT)
    ax.text(x, y + s * 0.27, label, fontsize=fontsize, color=C_ACCENT,
            ha="center", va="bottom" if up else "top", zorder=7)


def res_h(ax, x0, x1, y, label=None, lpos="top", dy=0.18, fontsize=8.0):
    xm = 0.5 * (x0 + x1)
    rw, rh = 0.56, 0.20
    wire(ax, [(x0, y), (xm - rw / 2, y)])
    wire(ax, [(xm + rw / 2, y), (x1, y)])
    ax.add_patch(patches.Rectangle((xm - rw / 2, y - rh / 2), rw, rh,
                                   facecolor="white", edgecolor=C_COMP, lw=1.0, zorder=4))
    if label:
        oy = dy if lpos == "top" else -dy
        va = "bottom" if lpos == "top" else "top"
        ax.text(xm, y + oy, label, fontsize=fontsize, color=C_COMP, ha="center", va=va, zorder=7)


def res_v(ax, x, y0, y1, label=None, lpos="right", dx=0.16, fontsize=8.0):
    ym = 0.5 * (y0 + y1)
    rw, rh = 0.20, 0.52
    ylo, yhi = min(y0, y1), max(y0, y1)
    wire(ax, [(x, ylo), (x, ym - rh / 2)])
    wire(ax, [(x, ym + rh / 2), (x, yhi)])
    ax.add_patch(patches.Rectangle((x - rw / 2, ym - rh / 2), rw, rh,
                                   facecolor="white", edgecolor=C_COMP, lw=1.0, zorder=4))
    if label:
        ox = dx if lpos == "right" else -dx
        ha = "left" if lpos == "right" else "right"
        ax.text(x + ox, ym, label, fontsize=fontsize, color=C_COMP, ha=ha, va="center", zorder=7)


def cap_h(ax, x0, x1, y, label=None, lpos="top", dy=0.22, fontsize=8.0):
    xm = 0.5 * (x0 + x1)
    gap, ph = 0.11, 0.34
    wire(ax, [(x0, y), (xm - gap / 2, y)])
    wire(ax, [(xm + gap / 2, y), (x1, y)])
    wire(ax, [(xm - gap / 2, y - ph / 2), (xm - gap / 2, y + ph / 2)], lw=1.2, color=C_COMP)
    wire(ax, [(xm + gap / 2, y - ph / 2), (xm + gap / 2, y + ph / 2)], lw=1.2, color=C_COMP)
    if label:
        oy = dy if lpos == "top" else -dy
        va = "bottom" if lpos == "top" else "top"
        ax.text(xm, y + oy, label, fontsize=fontsize, color=C_COMP, ha="center", va=va, zorder=7)


def cap_v(ax, x, y0, y1, label=None, lpos="right", dx=0.22, fontsize=8.0):
    ym = 0.5 * (y0 + y1)
    gap, pw = 0.11, 0.34
    ylo, yhi = min(y0, y1), max(y0, y1)
    wire(ax, [(x, ylo), (x, ym - gap / 2)])
    wire(ax, [(x, ym + gap / 2), (x, yhi)])
    wire(ax, [(x - pw / 2, ym - gap / 2), (x + pw / 2, ym - gap / 2)], lw=1.2, color=C_COMP)
    wire(ax, [(x - pw / 2, ym + gap / 2), (x + pw / 2, ym + gap / 2)], lw=1.2, color=C_COMP)
    if label:
        ox = dx if lpos == "right" else -dx
        ha = "left" if lpos == "right" else "right"
        ax.text(x + ox, ym, label, fontsize=fontsize, color=C_COMP, ha=ha, va="center", zorder=7)


def diode_h(ax, x0, x1, y, forward=True, label=None, lpos="top", dy=0.22, fontsize=8.0):
    xm = 0.5 * (x0 + x1)
    dw, dh = 0.24, 0.26
    wire(ax, [(x0, y), (xm - dw / 2, y)])
    wire(ax, [(xm + dw / 2, y), (x1, y)])
    if forward:
        pts = [(xm - dw / 2, y - dh / 2), (xm - dw / 2, y + dh / 2), (xm + dw / 2, y)]
        bar_x = xm + dw / 2
    else:
        pts = [(xm + dw / 2, y - dh / 2), (xm + dw / 2, y + dh / 2), (xm - dw / 2, y)]
        bar_x = xm - dw / 2
    ax.add_patch(patches.Polygon(pts, closed=True, facecolor="white", edgecolor=C_COMP, lw=1.0, zorder=4))
    wire(ax, [(bar_x, y - dh / 2), (bar_x, y + dh / 2)], lw=1.2, color=C_COMP, zorder=5)
    if label:
        oy = dy if lpos == "top" else -dy
        va = "bottom" if lpos == "top" else "top"
        ax.text(xm, y + oy, label, fontsize=fontsize, color=C_COMP, ha="center", va=va, zorder=7)


def diode_v(ax, x, y0, y1, up=True, label=None, lpos="right", dx=0.20, fontsize=8.0):
    ym = 0.5 * (y0 + y1)
    dw, dh = 0.24, 0.22
    ylo, yhi = min(y0, y1), max(y0, y1)
    wire(ax, [(x, ylo), (x, ym - dh / 2)])
    wire(ax, [(x, ym + dh / 2), (x, yhi)])
    if up:
        pts = [(x - dw / 2, ym - dh / 2), (x + dw / 2, ym - dh / 2), (x, ym + dh / 2)]
        bar_y = ym + dh / 2
    else:
        pts = [(x - dw / 2, ym + dh / 2), (x + dw / 2, ym + dh / 2), (x, ym - dh / 2)]
        bar_y = ym - dh / 2
    ax.add_patch(patches.Polygon(pts, closed=True, facecolor="white", edgecolor=C_COMP, lw=1.0, zorder=4))
    wire(ax, [(x - dw / 2, bar_y), (x + dw / 2, bar_y)], lw=1.2, color=C_COMP, zorder=5)
    if label:
        ox = dx if lpos == "right" else -dx
        ha = "left" if lpos == "right" else "right"
        ax.text(x + ox, ym, label, fontsize=fontsize, color=C_COMP, ha=ha, va="center", zorder=7)


def opamp(ax, xc, yc, w=1.05, h=1.05, plus_top=True, name="U1", name_dy=0.0):
    x_l = xc - w / 2
    x_r = xc + w / 2
    pts = [(x_l, yc - h / 2), (x_l, yc + h / 2), (x_r, yc)]
    ax.add_patch(patches.Polygon(pts, closed=True, facecolor="white", edgecolor=C_COMP, lw=1.15, zorder=4))
    y_top = yc + 0.26 * h
    y_bot = yc - 0.26 * h
    s_top = "+" if plus_top else r"$-$"
    s_bot = r"$-$" if plus_top else "+"
    ax.text(x_l + 0.14, y_top, s_top, fontsize=9.0, fontweight="bold", color=C_COMP, ha="center", va="center", zorder=6)
    ax.text(x_l + 0.14, y_bot, s_bot, fontsize=9.0, fontweight="bold", color=C_COMP, ha="center", va="center", zorder=6)
    ax.text(xc - 0.08, yc + name_dy, name, fontsize=8.5, fontweight="bold", color=C_ACCENT, ha="center", va="center", zorder=6)
    return (x_l, y_top), (x_l, y_bot), (x_r, yc)


def stage_box(ax, x0, y0, w, h, title):
    ax.add_patch(patches.FancyBboxPatch(
        (x0, y0), w, h, boxstyle="round,pad=0.04,rounding_size=0.10",
        facecolor=C_FILL, edgecolor=C_BOX, lw=0.8, ls="--", zorder=1
    ))
    ax.text(x0 + w / 2, y0 + h - 0.14, title, fontsize=8.5, fontweight="bold",
            color=C_ACCENT, ha="center", va="top", zorder=7)


def draw_afe_schematic():
    fig, ax = new_canvas(11.4, 6.8, (0.0, 14.4), (0.0, 8.6))

    # ==================== TOP ROW: Stages 1 & 2 ====================
    stage_box(ax, 1.35, 4.70, 5.20, 3.65, "输入限幅与固定前置放大级")
    stage_box(ax, 6.85, 4.70, 6.15, 3.65, "MCU 程控分档可变增益级")

    # Stage 1: Input clamping + U1 non-inverting preamp
    y_in = 7.15
    term(ax, 0.95, y_in, label="IN\n(换能器)", pos="left", dx=0.14, fontsize=8.0)
    res_h(ax, 0.95, 2.35, y_in, r"$R_1$", lpos="top", dy=0.14)
    x_cl = 2.55
    wire(ax, [(2.35, y_in), (x_cl, y_in)])
    dot(ax, x_cl, y_in)
    # Anti-parallel clamping diodes D1, D2 to GND
    wire(ax, [(x_cl, y_in), (x_cl, 6.75)])
    dot(ax, x_cl, 6.75)
    wire(ax, [(x_cl - 0.28, 6.75), (x_cl + 0.28, 6.75)])
    diode_v(ax, x_cl - 0.28, 5.85, 6.75, up=True, label=r"$D_1$", lpos="left", dx=0.16)
    diode_v(ax, x_cl + 0.28, 5.85, 6.75, up=False, label=r"$D_2$", lpos="right", dx=0.16)
    wire(ax, [(x_cl - 0.28, 5.85), (x_cl + 0.28, 5.85)])
    dot(ax, x_cl, 5.85)
    gnd(ax, x_cl, 5.85)

    # Coupling cap C1 + bias R2 to V_ref -> U1(+)
    cap_h(ax, x_cl, 3.65, y_in, r"$C_1$", lpos="top", dy=0.22)
    x_bias = 3.80
    wire(ax, [(3.65, y_in), (x_bias, y_in)])
    dot(ax, x_bias, y_in)
    res_v(ax, x_bias, 5.75, y_in, r"$R_2$", lpos="right", dx=0.14)
    rail(ax, x_bias, 5.75, r"$V_{\mathrm{ref}}$", up=False)

    u1_top, u1_bot, u1_out = opamp(ax, 5.25, 6.88, w=1.05, h=1.05, plus_top=True, name=r"$U_1$")
    wire(ax, [(x_bias, y_in), u1_top])

    # U1(-) feedback Rf1 + Rg1 + Cg1 -> GND
    x_u1fb = 4.65
    wire(ax, [u1_bot, (x_u1fb, u1_bot[1]), (x_u1fb, 5.95)])
    dot(ax, x_u1fb, 5.95)
    res_h(ax, x_u1fb, 6.00, 5.95, r"$R_{f1}$", lpos="top", dy=0.14)
    wire(ax, [(6.00, 5.95), (u1_out[0] + 0.25, 5.95), (u1_out[0] + 0.25, u1_out[1])])
    dot(ax, u1_out[0] + 0.25, u1_out[1])
    res_v(ax, x_u1fb, 5.35, 5.95, r"$R_{g1}$", lpos="right", dx=0.14)
    cap_v(ax, x_u1fb, 5.02, 5.35, r"$C_{g1}$", lpos="right", dx=0.18)
    gnd(ax, x_u1fb, 5.02)

    # Stage 2: U2 stepped variable gain
    u2_top, u2_bot, u2_out = opamp(ax, 8.70, 6.88, w=1.05, h=1.05, plus_top=True, name=r"$U_2$")
    wire(ax, [u1_out, (7.10, u1_out[1]), (7.10, u2_top[1]), u2_top])

    # U2(-) feedback Rf2 + analog switch bank S1
    x_u2fb = 7.75
    wire(ax, [u2_bot, (x_u2fb, u2_bot[1]), (x_u2fb, 5.80)])
    dot(ax, x_u2fb, 5.80)
    res_h(ax, x_u2fb, 9.55, 5.80, r"$R_{f2}$", lpos="top", dy=0.14)
    wire(ax, [(9.55, 5.80), (u2_out[0] + 0.32, 5.80), (u2_out[0] + 0.32, u2_out[1])])
    dot(ax, u2_out[0] + 0.32, u2_out[1])

    # Switch bank box S1
    ax.add_patch(patches.FancyBboxPatch(
        (9.85, 5.15), 2.85, 1.35, boxstyle="round,pad=0.03,rounding_size=0.06",
        facecolor="white", edgecolor=C_ACCENT, lw=0.9, ls="-", zorder=4
    ))
    ax.text(11.27, 6.38, r"$S_1$ (程控分档开关)", fontsize=7.8, fontweight="bold", color=C_ACCENT, ha="center", va="top", zorder=6)
    ax.text(11.27, 5.88, r"选择 $R_{g2,0}\!\sim\!R_{g2,3}$", fontsize=7.6, color=C_COMP, ha="center", va="center", zorder=6)
    ax.text(11.27, 5.42, r"串联 $C_{g2}$ 隔直入地", fontsize=7.4, color=C_NOTE, ha="center", va="center", zorder=6)
    wire(ax, [(x_u2fb, 5.80), (x_u2fb, 5.55), (9.85, 5.55)])

    # MCU control arrow into S1 from bottom (no crossing SIG_VGA)
    ax.annotate("", xy=(11.27, 5.13), xytext=(11.27, 4.60),
                arrowprops=dict(arrowstyle="-|>", color=C_ACCENT, lw=1.0), zorder=6)
    ax.text(11.27, 4.55, "MCU 增益控制 GAIN_SEL[1:0]", fontsize=7.6, color=C_ACCENT, ha="center", va="top", zorder=7)

    # Output port SIG_VGA
    wire(ax, [u2_out, (13.30, u2_out[1])])
    term(ax, 13.30, u2_out[1], label="SIG_VGA\n(至带通)", pos="right", dx=0.14, fontsize=8.0)

    # ==================== BOTTOM ROW: Stages 3 & 4 (4th-order MFB BPF) ====================
    stage_box(ax, 1.35, 0.35, 5.55, 3.90, "第一级二阶 MFB 带通滤波（9–13 kHz）")
    stage_box(ax, 7.20, 0.35, 5.80, 3.90, "第二级二阶 MFB 带通滤波（9–13 kHz）")

    def mfb_stage(x_in, y_sig, r1_lbl, r2_lbl, c1_lbl, c2_lbl, r3_lbl, uname):
        res_h(ax, x_in, x_in + 1.15, y_sig, r1_lbl, lpos="top", dy=0.14)
        xm = x_in + 1.30
        wire(ax, [(x_in + 1.15, y_sig), (xm, y_sig)])
        dot(ax, xm, y_sig)
        # R_shunt down to V_ref
        res_v(ax, xm, 0.92, y_sig, r2_lbl, lpos="left", dx=0.14)
        rail(ax, xm, 0.92, r"$V_{\mathrm{ref}}$", up=False)
        # C_series to U(-) top input
        xc_op = x_in + 3.45
        ut, ub, uo = opamp(ax, xc_op, y_sig - 0.27, w=1.05, h=1.05, plus_top=False, name=uname)
        cap_h(ax, xm, ut[0], y_sig, c1_lbl, lpos="top", dy=0.22)
        dot(ax, ut[0] - 0.12, y_sig)
        # U(+) to V_ref
        wire(ax, [ub, (ub[0] - 0.25, ub[1]), (ub[0] - 0.25, 0.92)])
        rail(ax, ub[0] - 0.25, 0.92, r"$V_{\mathrm{ref}}$", up=False)
        # Upper feedback C2 from xm to output
        x_out = uo[0] + 0.35
        wire(ax, [uo, (x_out, uo[1])])
        dot(ax, x_out, uo[1])
        wire(ax, [(xm, y_sig), (xm, y_sig + 0.68)])
        cap_h(ax, xm, ut[0] - 0.25, y_sig + 0.68, c2_lbl, lpos="top", dy=0.20)
        wire(ax, [(ut[0] - 0.25, y_sig + 0.68), (x_out, y_sig + 0.68), (x_out, uo[1])])
        # Topmost feedback R3 from U(-) to output
        wire(ax, [(ut[0] - 0.12, y_sig), (ut[0] - 0.12, y_sig + 1.24)])
        res_h(ax, ut[0] - 0.12, x_out, y_sig + 1.24, r3_lbl, lpos="top", dy=0.14)
        wire(ax, [(x_out, y_sig + 1.24), (x_out, y_sig + 0.68)])
        dot(ax, x_out, y_sig + 0.68)
        return x_out, uo[1]

    y_bpf = 2.05
    term(ax, 0.95, y_bpf, label="SIG_VGA", pos="left", dx=0.14, fontsize=8.0)
    wire(ax, [(0.95, y_bpf), (1.55, y_bpf)])
    x3_out, y3_out = mfb_stage(1.55, y_bpf, r"$R_{31}$", r"$R_{32}$", r"$C_{31}$", r"$C_{32}$", r"$R_{33}$", r"$U_3$")

    wire(ax, [(x3_out, y3_out), (7.45, y3_out), (7.45, y_bpf)])
    x4_out, y4_out = mfb_stage(7.45, y_bpf, r"$R_{41}$", r"$R_{42}$", r"$C_{41}$", r"$C_{42}$", r"$R_{43}$", r"$U_4$")

    # Split output to ADC and Wakeup
    x_sp = 12.60
    wire(ax, [(x4_out, y4_out), (x_sp, y4_out)])
    dot(ax, x_sp, y4_out)
    wire(ax, [(x_sp, y4_out), (x_sp, y4_out + 0.50), (13.30, y4_out + 0.50)])
    wire(ax, [(x_sp, y4_out), (x_sp, y4_out - 0.50), (13.30, y4_out - 0.50)])
    term(ax, 13.30, y4_out + 0.50, label="OUT_ADC\n(至 ADC)", pos="right", dx=0.14, fontsize=8.0)
    term(ax, 13.30, y4_out - 0.50, label="TO_WAKEUP\n(至唤醒)", pos="right", dx=0.14, fontsize=8.0)

    ax.text(7.20, 0.08, r"注：单电源供电下各偏置节点接参考电压 $V_{\mathrm{ref}}=V_{\mathrm{CC}}/2$；通带 $9\text{–}13\,\mathrm{kHz}$，总增益上限约 $84\,\mathrm{dB}$。",
            fontsize=8.0, color=C_NOTE, ha="center", va="bottom")

    out_pdf = OUTDIR / "afe_preamp_schematic.pdf"
    fig.savefig(out_pdf, bbox_inches="tight", pad_inches=0.06)
    plt.close(fig)
    print("Saved", out_pdf)


def draw_wakeup_schematic():
    fig, ax = new_canvas(11.4, 4.4, (0.0, 15.2), (0.0, 5.4))

    stage_box(ax, 1.45, 0.45, 4.55, 4.50, r"$13\,\mathrm{kHz}$ 高 $Q$ 窄带选频级")
    stage_box(ax, 6.25, 0.45, 3.85, 4.50, r"包络检波与 $1\,\mathrm{s}$ 时长积分级")
    stage_box(ax, 10.35, 0.45, 4.10, 4.50, "迟滞比较与中断输出级")

    # Stage 1: 13 kHz narrowband MFB bandpass (U5)
    y_sig = 2.65
    term(ax, 1.05, y_sig, label="FROM_AFE\n(前放输出)", pos="left", dx=0.14, fontsize=8.0)
    wire(ax, [(1.05, y_sig), (1.65, y_sig)])
    res_h(ax, 1.65, 2.75, y_sig, r"$R_{51}$", lpos="top", dy=0.14)
    xm = 2.90
    wire(ax, [(2.75, y_sig), (xm, y_sig)])
    dot(ax, xm, y_sig)
    res_v(ax, xm, 1.30, y_sig, r"$R_{52}$", lpos="left", dx=0.14)
    rail(ax, xm, 1.30, r"$V_{\mathrm{ref}}$", up=False)

    ut5, ub5, uo5 = opamp(ax, 4.70, y_sig - 0.27, w=1.05, h=1.05, plus_top=False, name=r"$U_5$")
    cap_h(ax, xm, ut5[0], y_sig, r"$C_{51}$", lpos="top", dy=0.22)
    dot(ax, ut5[0] - 0.12, y_sig)
    wire(ax, [ub5, (ub5[0] - 0.25, ub5[1]), (ub5[0] - 0.25, 1.30)])
    rail(ax, ub5[0] - 0.25, 1.30, r"$V_{\mathrm{ref}}$", up=False)

    x5_out = uo5[0] + 0.35
    wire(ax, [uo5, (x5_out, uo5[1])])
    dot(ax, x5_out, uo5[1])
    wire(ax, [(xm, y_sig), (xm, y_sig + 0.80)])
    cap_h(ax, xm, x5_out, y_sig + 0.80, r"$C_{52}$", lpos="top", dy=0.20)
    wire(ax, [(x5_out, y_sig + 0.80), (x5_out, uo5[1])])

    wire(ax, [(ut5[0] - 0.12, y_sig), (ut5[0] - 0.12, y_sig + 1.42)])
    res_h(ax, ut5[0] - 0.12, x5_out, y_sig + 1.42, r"$R_{53}$", lpos="top", dy=0.14)
    wire(ax, [(x5_out, y_sig + 1.42), (x5_out, y_sig + 0.80)])
    dot(ax, x5_out, y_sig + 0.80)

    # Stage 2: Envelope detector + 1 s integrator
    y_det = uo5[1]
    wire(ax, [(x5_out, y_det), (6.45, y_det)])
    cap_h(ax, 6.45, 7.35, y_det, r"$C_6$", lpos="top", dy=0.22)
    x_d3 = 7.48
    wire(ax, [(7.35, y_det), (x_d3, y_det)])
    dot(ax, x_d3, y_det)
    diode_v(ax, x_d3, 1.25, y_det, up=True, label=r"$D_3$", lpos="left", dx=0.16)
    gnd(ax, x_d3, 1.25)

    diode_h(ax, x_d3, 8.40, y_det, forward=True, label=r"$D_4$", lpos="top", dy=0.20)
    res_h(ax, 8.40, 9.35, y_det, r"$R_6$", lpos="top", dy=0.14)
    x_env = 9.50
    wire(ax, [(9.35, y_det), (x_env, y_det)])
    dot(ax, x_env, y_det)
    ax.text(x_env, y_det + 0.22, r"$V_{\mathrm{env}}$", fontsize=8.2, color=C_ACCENT, ha="center", va="bottom")

    # Parallel C7 and R7 to GND
    wire(ax, [(x_env - 0.25, y_det), (x_env + 0.25, y_det)])
    cap_v(ax, x_env - 0.25, 1.25, y_det, r"$C_7$", lpos="left", dx=0.18)
    res_v(ax, x_env + 0.25, 1.25, y_det, r"$R_7$", lpos="right", dx=0.14)
    wire(ax, [(x_env - 0.25, 1.25), (x_env + 0.25, 1.25)])
    dot(ax, x_env, 1.25)
    gnd(ax, x_env, 1.25)

    # Stage 3: Hysteresis comparator (U6) + interrupt output
    ut6, ub6, uo6 = opamp(ax, 12.65, 2.55, w=1.05, h=1.05, plus_top=True, name=r"$U_6$")
    wire(ax, [(x_env, y_det), (10.50, y_det), (10.50, ut6[1])])
    res_h(ax, 10.50, 11.40, ut6[1], r"$R_8$", lpos="top", dy=0.14)
    wire(ax, [(11.40, ut6[1]), ut6])
    dot(ax, 11.45, ut6[1])

    # Positive hysteresis feedback R9 above U6
    x6_out = uo6[0] + 0.25
    wire(ax, [uo6, (x6_out, uo6[1])])
    dot(ax, x6_out, uo6[1])
    wire(ax, [(11.45, ut6[1]), (11.45, 3.60)])
    res_h(ax, 11.45, x6_out, 3.60, r"$R_9$", lpos="top", dy=0.14)
    wire(ax, [(x6_out, 3.60), (x6_out, uo6[1])])

    # Threshold divider on U6(-) cleanly to the right of R8
    x_th = 11.75
    wire(ax, [ub6, (x_th, ub6[1])])
    dot(ax, x_th, ub6[1])
    ax.text(x_th - 0.12, ub6[1] + 0.10, r"$V_{\mathrm{th}}$", fontsize=8.0, color=C_ACCENT, ha="right", va="bottom")
    res_v(ax, x_th, ub6[1], 3.25, r"$R_{10}$", lpos="left", dx=0.12)
    rail(ax, x_th, 3.25, r"$V_{\mathrm{DD}}$", up=True)
    res_v(ax, x_th - 0.28, 1.25, ub6[1], r"$R_{11}$", lpos="left", dx=0.12)
    cap_v(ax, x_th + 0.20, 1.25, ub6[1], r"$C_8$", lpos="right", dx=0.16)
    wire(ax, [(x_th - 0.28, ub6[1]), (x_th + 0.20, ub6[1])])
    wire(ax, [(x_th - 0.28, 1.25), (x_th + 0.20, 1.25)])
    dot(ax, x_th, 1.25)
    gnd(ax, x_th, 1.25)

    # Pull-up R12 + series R13 -> WAKE_INT
    x6_pu = x6_out + 0.22
    wire(ax, [(x6_out, uo6[1]), (x6_pu, uo6[1])])
    dot(ax, x6_pu, uo6[1])
    res_v(ax, x6_pu, uo6[1], 3.55, r"$R_{12}$", lpos="right", dx=0.12)
    rail(ax, x6_pu, 3.55, r"$V_{\mathrm{DD}}$", up=True)
    res_h(ax, x6_pu, 14.30, uo6[1], r"$R_{13}$", lpos="top", dy=0.14)
    wire(ax, [(14.30, uo6[1]), (14.60, uo6[1])])
    term(ax, 14.60, uo6[1], label="WAKE_INT\n(至 EXTI)", pos="right", dx=0.14, fontsize=8.0)

    ax.text(7.60, 0.08, r"注：时间常数 $\tau_w=(R_6\parallel R_7)C_7$ 适配 $1\,\mathrm{s}$ 唤醒脉宽，抑制短时脉冲噪声误触发。",
            fontsize=8.0, color=C_NOTE, ha="center", va="bottom")

    out_pdf = OUTDIR / "wakeup_circuit_schematic.pdf"
    fig.savefig(out_pdf, bbox_inches="tight", pad_inches=0.06)
    plt.close(fig)
    print("Saved", out_pdf)


def inductor_h(ax, x0, x1, y, label=None, lpos="top", dy=0.22, fontsize=8.0):
    xm = 0.5 * (x0 + x1)
    n_arc = 4
    r = 0.11
    total_w = 2 * n_arc * r
    x_start = xm - total_w / 2
    wire(ax, [(x0, y), (x_start, y)])
    wire(ax, [(x_start + total_w, y), (x1, y)])
    for k in range(n_arc):
        cx = x_start + (2 * k + 1) * r
        arc = patches.Arc((cx, y), 2 * r, 2 * r, angle=0, theta1=0, theta2=180,
                          edgecolor=C_COMP, lw=1.1, zorder=4)
        ax.add_patch(arc)
    if label:
        oy = dy if lpos == "top" else -dy
        va = "bottom" if lpos == "top" else "top"
        ax.text(xm, y + oy, label, fontsize=fontsize, color=C_COMP, ha="center", va=va, zorder=7)


def draw_tr_switch_schematic():
    fig, ax = new_canvas(11.4, 5.1, (0.0, 15.2), (0.0, 6.8))

    stage_box(ax, 1.35, 0.50, 2.75, 5.95, "换能器与阻抗匹配")
    stage_box(ax, 4.35, 0.50, 5.10, 5.95, "收发切换与 MCU 驱动级")
    stage_box(ax, 9.70, 3.60, 4.25, 2.85, "发射升压匹配支路")
    stage_box(ax, 9.70, 0.50, 4.25, 2.85, "接收保护支路")

    # ==================== Left: Transducer + Tuning Inductor Lm ====================
    y_com = 4.55
    term(ax, 1.00, y_com, label="XDUCER\n(换能器)", pos="left", dx=0.14, fontsize=8.0)
    wire(ax, [(1.00, y_com), (1.75, y_com)])
    inductor_h(ax, 1.75, 3.45, y_com, r"$L_m$", lpos="top", dy=0.22)
    wire(ax, [(3.45, y_com), (4.85, y_com)])

    # ==================== Middle Upper: SPDT Switch K1-1 ====================
    x_com = 4.85
    x_out_sw = 6.95
    y_no = 5.05
    y_nc = 4.05
    # COM, NO, NC contacts
    ax.add_patch(patches.Circle((x_com, y_com), 0.06, facecolor="white", edgecolor=C_COMP, lw=1.0, zorder=5))
    ax.add_patch(patches.Circle((x_out_sw, y_no), 0.06, facecolor="white", edgecolor=C_COMP, lw=1.0, zorder=5))
    ax.add_patch(patches.Circle((x_out_sw, y_nc), 0.06, facecolor="white", edgecolor=C_COMP, lw=1.0, zorder=5))
    # Switch arm closed to NC by default (zero coil power in standby/RX)
    wire(ax, [(x_com + 0.05, y_com - 0.02), (x_out_sw - 0.05, y_nc + 0.02)], lw=1.5, color=C_ACCENT, zorder=6)
    ax.text(x_com - 0.05, y_com + 0.16, "COM", fontsize=7.6, color=C_ACCENT, ha="center", va="bottom")
    ax.text(x_out_sw + 0.08, y_no + 0.14, "NO", fontsize=7.6, color=C_ACCENT, ha="left", va="bottom")
    ax.text(x_out_sw + 0.08, y_nc - 0.14, "NC", fontsize=7.6, color=C_ACCENT, ha="left", va="top")
    ax.text(5.90, 5.45, r"$K_{1\mathrm{-}1}$ (单刀双掷)", fontsize=7.8, color=C_COMP, ha="center", va="bottom")

    # ==================== Middle Lower: Relay Coil K1 + Flyback Df + Q1 Driver ====================
    x_coil = 7.65
    y_c_top = 2.85
    y_c_bot = 2.05
    # Coil box
    ax.add_patch(patches.Rectangle((x_coil - 0.22, y_c_bot), 0.44, y_c_top - y_c_bot,
                                   facecolor="white", edgecolor=C_COMP, lw=1.0, zorder=4))
    wire(ax, [(x_coil - 0.22, y_c_bot), (x_coil + 0.22, y_c_top)], lw=0.9, color=C_COMP, zorder=5)
    ax.text(x_coil - 0.30, 0.5 * (y_c_top + y_c_bot), r"$K_1$", fontsize=8.5, fontweight="bold", color=C_ACCENT, ha="right", va="center")

    # Mechanical dashed linkage from K1 coil to K1-1 arm
    wire(ax, [(5.90, 2.45), (5.90, 4.30)], lw=0.9, ls="--", color=C_BOX, zorder=3)
    wire(ax, [(5.90, 2.45), (x_coil - 0.22, 2.45)], lw=0.9, ls="--", color=C_BOX, zorder=3)

    # Top of coil -> V_CC, parallel flyback diode Df
    wire(ax, [(x_coil, y_c_top), (x_coil, 3.20)])
    dot(ax, x_coil, 3.20)
    rail(ax, x_coil, 3.20, r"$V_{\mathrm{CC}}$", up=True)
    x_df = 8.55
    wire(ax, [(x_coil, 3.20), (x_df, 3.20)])
    diode_v(ax, x_df, 1.80, 3.20, up=True, label=r"$D_f$", lpos="right", dx=0.16)
    wire(ax, [(x_coil, y_c_bot), (x_coil, 1.80), (x_df, 1.80)])
    dot(ax, x_coil, 1.80)

    # NPN Transistor Q1 below coil
    xc_q = 6.50
    yc_q = 1.45
    ax.add_patch(patches.Circle((xc_q, yc_q), 0.32, facecolor="white", edgecolor=C_COMP, lw=1.0, zorder=4))
    wire(ax, [(xc_q - 0.12, yc_q - 0.18), (xc_q - 0.12, yc_q + 0.18)], lw=1.6, color=C_COMP, zorder=5)
    # Base
    wire(ax, [(xc_q - 0.32, yc_q), (xc_q - 0.12, yc_q)], lw=1.0, color=C_COMP, zorder=5)
    # Collector -> coil bottom
    wire(ax, [(xc_q - 0.12, yc_q + 0.08), (xc_q + 0.12, yc_q + 0.22), (xc_q + 0.12, 1.80), (x_coil, 1.80)], lw=1.0, color=C_COMP, zorder=5)
    # Emitter -> GND
    wire(ax, [(xc_q - 0.12, yc_q - 0.08), (xc_q + 0.12, yc_q - 0.22), (xc_q + 0.12, 0.92)], lw=1.0, color=C_COMP, zorder=5)
    gnd(ax, xc_q + 0.12, 0.92)
    ax.text(xc_q + 0.38, yc_q - 0.18, r"$Q_1$", fontsize=8.2, fontweight="bold", color=C_ACCENT, ha="left", va="center")

    # TX_EN input -> Rb -> Rpd -> Q1 base
    term(ax, 4.70, yc_q, label="TX_EN\n(MCU)", pos="left", dx=0.14, fontsize=7.8)
    res_h(ax, 4.70, 5.70, yc_q, r"$R_b$", lpos="top", dy=0.14)
    wire(ax, [(5.70, yc_q), (xc_q - 0.32, yc_q)])
    dot(ax, 5.82, yc_q)
    res_v(ax, 5.82, 0.92, yc_q, r"$R_{pd}$", lpos="left", dx=0.14)
    gnd(ax, 5.82, 0.92)

    # ==================== Right Upper: TX Step-up Transformer T1 ====================
    wire(ax, [(x_out_sw, y_no), (10.25, y_no)])
    # Transformer T1 (secondary on left, primary on right)
    xt_l, xt_r = 11.15, 11.65
    inductor_h(ax, 10.25, xt_l, y_no, None)
    # Draw vertical dual core bars between coils
    wire(ax, [(11.35, y_no - 0.55), (11.35, y_no + 0.35)], lw=1.3, color=C_COMP)
    wire(ax, [(11.45, y_no - 0.55), (11.45, y_no + 0.35)], lw=1.3, color=C_COMP)
    # Secondary ground return
    wire(ax, [(10.25, y_no), (10.25, 4.10)])
    gnd(ax, 10.25, 4.10)
    # Primary side -> TX_PA
    inductor_h(ax, xt_r, 12.85, y_no, None)
    wire(ax, [(xt_r, y_no), (xt_r, 4.10)])
    gnd(ax, xt_r, 4.10)
    ax.text(11.40, y_no + 0.45, r"$T_1$ (升压匹配)", fontsize=8.0, color=C_COMP, ha="center", va="bottom")
    wire(ax, [(12.85, y_no), (14.20, y_no)])
    term(ax, 14.20, y_no, label="TX_PA\n(功放)", pos="right", dx=0.14, fontsize=8.0)

    # ==================== Right Lower: RX Protection (Rp + Dp1/Dp2) ====================
    y_rx = 1.90
    wire(ax, [(x_out_sw, y_nc), (9.10, y_nc), (9.10, y_rx), (10.15, y_rx)])
    res_h(ax, 10.15, 11.45, y_rx, r"$R_p$", lpos="top", dy=0.14)
    x_dp = 11.95
    wire(ax, [(11.45, y_rx), (x_dp, y_rx)])
    dot(ax, x_dp, y_rx)
    wire(ax, [(x_dp, y_rx), (x_dp, 1.55)])
    dot(ax, x_dp, 1.55)
    wire(ax, [(x_dp - 0.28, 1.55), (x_dp + 0.28, 1.55)])
    diode_v(ax, x_dp - 0.28, 0.85, 1.55, up=True, label=r"$D_{p1}$", lpos="left", dx=0.14)
    diode_v(ax, x_dp + 0.28, 0.85, 1.55, up=False, label=r"$D_{p2}$", lpos="right", dx=0.14)
    wire(ax, [(x_dp - 0.28, 0.85), (x_dp + 0.28, 0.85)])
    dot(ax, x_dp, 0.85)
    gnd(ax, x_dp, 0.85)

    wire(ax, [(x_dp, y_rx), (14.20, y_rx)])
    term(ax, 14.20, y_rx, label="TO_AFE\n(至前放)", pos="right", dx=0.14, fontsize=8.0)

    ax.text(7.60, 0.10, r"注：值守与接收时 TX_EN=0，$K_1$ 断电且默认闭合于 NC；发射时 TX_EN=1，$Q_1$ 导通切至 NO 并物理隔离接收前端。",
            fontsize=7.8, color=C_NOTE, ha="center", va="bottom")

    out_pdf = OUTDIR / "tr_switch_schematic.pdf"
    fig.savefig(out_pdf, bbox_inches="tight", pad_inches=0.06)
    plt.close(fig)
    print("Saved", out_pdf)


if __name__ == "__main__":
    draw_afe_schematic()
    draw_wakeup_schematic()
    draw_tr_switch_schematic()
