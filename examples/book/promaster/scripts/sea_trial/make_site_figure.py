# -*- coding: utf-8 -*-
"""从 Google 协作平台 3x 高清截图中裁剪胶州湾海试卫星点位图，
并生成符合论文排版规范的双栏白底插图：
  - (a) 胶州湾海试试验点位标注图（无网页控件/水印）
  - (b) 水声收发布放垂直剖面示意（含 WGS-84 坐标与基线参数）
输出：
  - figures/chap05fig/jiaozhou_trial_map.png
  - figures/chap05fig/jiaozhou_trial_site.pdf
"""

from __future__ import annotations

import pathlib

import matplotlib
import numpy as np
from PIL import Image

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patches as patches

plt.rcParams.update({
    "font.family": "serif",
    "font.serif": ["SimSun", "Songti SC", "Noto Serif CJK SC", "DejaVu Serif"],
    "font.size": 8.5,
    "axes.linewidth": 0.6,
    "axes.unicode_minus": False,
    "mathtext.fontset": "stix",
    "legend.frameon": False,
    "savefig.bbox": "tight",
    "savefig.pad_inches": 0.03,
})

ROOT = pathlib.Path(__file__).resolve().parents[2]
FIGDIR = ROOT / "figures" / "chap05fig"
SCRATCH = pathlib.Path(
    r"C:\Users\admin\.gemini\antigravity\brain\5ff3d3a9-2d60-4ec2-954c-c806f015fb61\scratch"
)
FIGDIR.mkdir(parents=True, exist_ok=True)
SCRATCH.mkdir(parents=True, exist_ok=True)

SRC_3X = pathlib.Path(r"C:\Users\admin\AppData\Local\Temp\chrome-devtools-mcp-mjULqz\screenshot.png")
SRC_2X = pathlib.Path(
    r"C:\Users\admin\.gemini\antigravity\brain\9ffb8407-481b-43e9-b616-09f2bbbfb193\.system_generated\steps\87\media_0.png"
)


def main():
    map_png = FIGDIR / "jiaozhou_trial_map.png"
    if SRC_3X.exists():
        im = Image.open(SRC_3X)
        crop_box = (360, 575, 2620, 2205)
        map_crop = im.crop(crop_box)
        map_crop.save(map_png)
    elif map_png.exists():
        map_crop = Image.open(map_png)
    else:
        im = Image.open(SRC_2X)
        crop_box = (240, 383, 1747, 1470)
        map_crop = im.crop(crop_box)
        map_crop.save(map_png)
    map_arr = np.asarray(map_crop)

    fig, (ax1, ax2) = plt.subplots(
        1, 2,
        figsize=(6.4, 3.15),
        gridspec_kw={"width_ratios": [1.50, 1.0], "wspace": 0.14},
    )

    # ---------------- (a) 卫星点位标注图 ----------------
    ax1.imshow(map_arr, interpolation="none")
    ax1.set_xticks([])
    ax1.set_yticks([])
    for sp in ax1.spines.values():
        sp.set_linewidth(0.6)
        sp.set_color("#334155")

    # 顶部图例条（白底，无遮挡）
    h_tx = plt.Line2D([], [], marker="o", ls="None", ms=5.0, mfc="none", mec="#e74c3c", mew=1.5, label="发射端 Tx (5 m)")
    h_rx = plt.Line2D([], [], marker="o", ls="None", ms=5.0, mfc="none", mec="#00b4d8", mew=1.5, label="接收端 Rx (10 m)")
    h_ln = plt.Line2D([], [], color="#00b4d8", ls="--", lw=1.1, label="1.50 km 基线")
    ax1.legend(
        handles=[h_tx, h_rx, h_ln],
        loc="lower center",
        bbox_to_anchor=(0.5, 1.01),
        ncol=3,
        fontsize=7.3,
        handletextpad=0.35,
        columnspacing=0.9,
        borderpad=0.1,
    )

    # 右上角简洁指北针
    ax1.annotate(
        "", xy=(0.94, 0.94), xytext=(0.94, 0.80),
        xycoords="axes fraction", textcoords="axes fraction",
        arrowprops=dict(arrowstyle="-|>", color="white", lw=1.1, mutation_scale=9),
    )
    ax1.text(0.94, 0.74, "N", transform=ax1.transAxes, color="white",
             fontsize=7.5, fontweight="bold", ha="center", va="top")

    # 分图题将在绘图末统一对齐底部水平基线

    # ---------------- (b) 水声收发布放垂直剖面示意 ----------------
    ax2.set_xlim(0.0, 10.0)
    ax2.set_ylim(-7.6, 1.35)
    ax2.axis("off")

    # 水体背景与海面
    water = patches.Rectangle((0.3, -4.6), 9.4, 4.6, facecolor="#edf6fa", edgecolor="none", zorder=0)
    ax2.add_patch(water)
    ax2.plot([0.3, 9.7], [0.0, 0.0], color="#1f6f8b", lw=1.1, zorder=2)
    ax2.text(0.45, 0.22, "海面 (0 m)", color="#1f6f8b", fontsize=7.5, ha="left", va="bottom")

    # 海底
    seabed = patches.Rectangle((0.3, -5.45), 9.4, 0.85, facecolor="#e5e7eb", edgecolor="none", zorder=1)
    ax2.add_patch(seabed)
    ax2.plot([0.3, 9.7], [-4.6, -4.6], color="#475569", ls="--", lw=0.85, zorder=2)
    ax2.text(5.0, -5.025, "海底（水深约 60 m）", color="#334155", fontsize=7.5, ha="center", va="center", zorder=3)

    # Tx (5 m) 与 Rx (10 m)
    tx_x, tx_y = 1.65, -0.45
    rx_x, rx_y = 8.35, -0.90
    ax2.plot([tx_x, tx_x], [0.0, tx_y], color="#64748b", lw=0.7, zorder=2)
    ax2.plot([rx_x, rx_x], [0.0, rx_y], color="#64748b", lw=0.7, zorder=2)
    ax2.plot(tx_x, tx_y, marker="o", ms=5.5, mfc="white", mec="#e74c3c", mew=1.5, zorder=4)
    ax2.plot(rx_x, rx_y, marker="o", ms=5.5, mfc="white", mec="#00b4d8", mew=1.5, zorder=4)
    ax2.text(tx_x, tx_y - 0.42, "Tx (5 m)", color="#c0392b", fontsize=7.5, ha="center", va="top")
    ax2.text(rx_x, rx_y - 0.42, "Rx (10 m)", color="#0284c7", fontsize=7.5, ha="center", va="top")

    # 直达声线斜距
    ax2.plot([tx_x, rx_x], [tx_y, rx_y], color="#d97706", ls="--", lw=1.05, zorder=3)
    ax2.text(4.85, -1.85, "直达声线斜距 ≈ 1500.01 m", color="#b45309", fontsize=7.1, ha="center", va="top")

    # 水平距离标尺
    ax2.annotate(
        "", xy=(rx_x, -3.25), xytext=(tx_x, -3.25),
        arrowprops=dict(arrowstyle="<->", color="#334155", lw=0.75),
    )
    ax2.plot([tx_x, tx_x], [-3.05, -3.45], color="#334155", lw=0.7)
    ax2.plot([rx_x, rx_x], [-3.05, -3.45], color="#334155", lw=0.7)
    ax2.text(5.0, -3.02, "水平距离 1.50 km (1500 m)", color="#1e293b", fontsize=7.5, ha="center", va="bottom")

    # 紧凑坐标与基线参数说明（置于海底下方）
    coord_txt = (
        "Tx: 36.0265°N, 120.2765°E\n"
        "Rx: 36.0322°N, 120.2916°E\n"
        "基线方位角 65°  |  直达掠射角 0.19°"
    )
    ax2.text(5.0, -6.45, coord_txt, color="#334155", fontsize=6.8, ha="center", va="center", linespacing=1.35)

    # 统一对齐 (a)(b) 两个分图题的水平基线
    fig.canvas.draw()
    b1, b2 = ax1.get_position(), ax2.get_position()
    y_cap = min(b1.y0, b2.y0) - 0.035
    fig.text(0.5 * (b1.x0 + b1.x1), y_cap, "(a) 胶州湾海试试验点位标注图", color="black", fontsize=8.5, ha="center", va="top")
    fig.text(0.5 * (b2.x0 + b2.x1), y_cap, "(b) 水声收发布放垂直剖面示意", color="black", fontsize=8.5, ha="center", va="top")

    fig.savefig(FIGDIR / "jiaozhou_trial_site.pdf", dpi=600, bbox_inches="tight", pad_inches=0.05)
    fig.savefig(SCRATCH / "jiaozhou_trial_site.png", dpi=200)
    plt.close(fig)
    print("Saved:", FIGDIR / "jiaozhou_trial_site.pdf")


if __name__ == "__main__":
    main()
