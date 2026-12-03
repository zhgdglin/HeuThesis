# -*- coding: utf-8 -*-
"""临时：只跑两幅依赖帧结构的图，验证改动。用完即删。"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "scripts", "sim_sfh_mfsk"))
import sim_sfh_mfsk as S


def main():
    S.CONFIG["workers"] = 2
    r = S.fig_frame_waveform()
    print("frame:", {k: v for k, v in r.items() if k != "data_pattern"})
    print("data_pattern:", r["data_pattern"])
    r = S.fig_notch()
    print("notch decide:", r["decide"], "env_sym[0]:",
          [round(x, 2) for x in r["env_sym"][0]])


if __name__ == "__main__":
    main()
