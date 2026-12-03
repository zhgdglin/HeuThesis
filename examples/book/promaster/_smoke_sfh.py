# -*- coding: utf-8 -*-
"""临时冒烟测试：验证一跳两符号改动。用完即删。"""
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "scripts", "sim_sfh_mfsk"))
import sim_sfh_mfsk as S


def main():
    S.CONFIG["workers"] = 2
    t = time.time()
    for sc in ("S1", "S2", "S3"):
        r = S.run_point(12.0, sc, seed=1, n_frames=8)
        print(sc, {k: (round(v, 4) if isinstance(v, float) else v)
                   for k, v in r.items()})
    r = S.run_point(16.0, "S4", opts={"jsr_db": 0.0}, seed=4, n_frames=8)
    print("S4 jsr0", {k: (round(v, 4) if isinstance(v, float) else v)
                      for k, v in r.items()})
    r = S.run_point(12.0, "S3", opts={"ideal_sync": True}, seed=7, n_frames=8)
    print("S3 ideal", {k: (round(v, 4) if isinstance(v, float) else v)
                       for k, v in r.items()})
    r = S.run_point(12.0, "S3", opts={"fft_demod": True}, seed=8, n_frames=8)
    print("S3 fft", {k: (round(v, 4) if isinstance(v, float) else v)
                     for k, v in r.items()})
    print("elapsed", round(time.time() - t, 1), "s")


if __name__ == "__main__":
    main()
