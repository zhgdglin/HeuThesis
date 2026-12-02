# 第 4 章测距仿真

生成 `body/chap04.tex` 所用仿真图。脚本按论文中式 (4-13)(4-14)(4-15)(4-16)(4-18)(4-20)
实现分层声线正演与二分反演，不依赖除 numpy/matplotlib 以外的库。

## 运行

```bash
python scripts/sim_ranging/sim_ranging.py
```

输出到 `figures/sim_*.pdf`：

| 文件 | 用于 | 说明 |
|---|---|---|
| `sim_first_arrival.pdf` | 图 4.5 | 首达径判决：匹配滤波波形、时延误差统计、失败模式占比 |
| `sim_monotone.pdf` | 图 4.8 | 传播时间与水平距离随初始掠射角的单调关系 |
| `sim_bisect.pdf` | 图 4.9 | 二分残差收敛过程 |
| `sim_depth_interval.pdf` | 图 4.12 | 深度不确定度引起的水平距离与斜距区间宽度 |
| `sim_svp.pdf` | 图 4.7 | 剖面简化的几何形态（含细结构放大）与距离偏差随 $I_s$ 的变化 |
| `sim_ray_paths.pdf` | 图 4.2 | 声线传播路径族与海底；相对直线弦的弯曲量 |
| `sim_typical_profiles.pdf` | 图 4.14 | 正梯度/负梯度/深海声道剖面的声速结构与声线弯曲量 |
| `sim_convergence.pdf` | 图 4.15 | 三类典型剖面的二分残差收敛与迭代次数对比 |
| `sim_baselines.pdf` | 图 4.16 | 四组基线的水平距离误差随真实水平距离变化 |
| `sim_efficiency.pdf` | 图 4.10 | 二分迭代次数随容差的变化、两种搜索策略的运算次数 |
| `sim_realtime.pdf` | 图 4.17 | 剖面简化点数下距离偏差与逐层运算次数的折中 |
| `sim_error_budget.pdf` | 图 4.18 | 八项误差来源的独立贡献（$R=2$ km） |

`svp_bias_curve()` 只返回数值，不出图，供图 4.7(b)、表 4.2 与图 4.17 共用，
使三处引用同一组距离偏差；`fig_svp_tradeoff()` 复用同一函数。
`ray_path()` 与 `forward()` 共用同一套解析式，水平位移相差 $<10^{-11}$ m；
它只供绘图，不参与反演，故按层细分采样以得到光滑圆弧。

## 参数与假设

- **声速剖面为典型取值，不是实测值**。`profile_munk` 为 Munk 深海剖面（声道轴
  1300 m，落在 1000 m 作业深度之下，故 $z_a$ 至 $z_b$ 范围内声速单调减小），
  `profile_measured` 在其上叠加确定性细结构，`profile_thermocline` 为强跃层剖面。
  `profile_thermocline` 在 `run_error_budget` 中充当“跨海域失配”的真值剖面。
  `profile_positive`、`profile_negative`、`profile_channel` 为三类典型剖面
  （正梯度、负梯度、深海声道轴 400 m），用于声线轨迹与收敛性验证。
- 几何：$z_a=10\,\mathrm{m}$，$z_b=950\,\mathrm{m}$，作业深度 $1000\,\mathrm{m}$，
  基线对比的水平距离 $0.1$–$2.0\,\mathrm{km}$（同时给出相对误差）。
- 剖面精简点数取 `IS_ADOPT = 30`：DM-EICPS 为贪心选点，距离偏差随 $I_s$
  不严格单调，$I_s=16$–$20$ 恰落在细结构一侧的局部高点，故避开局部高点、
  取处于稳定区的 $I_s=30$。
- 时延误差（基线组）：$\sigma_t=20\,\mu\mathrm{s}$ 高斯抖动 + 6% 概率的 $60\,\mu\mathrm{s}$
  单边偏移，用于模拟首达径漏检；这是对检测误差的简化近似，不是多径信道的完整建模。
- 首达径检测（`DET`）：LFM 时宽 $16\,\mathrm{ms}$、带宽 $4\,\mathrm{kHz}$、两端 10% Tukey
  渐变；三径时延 $0/6.1/32.5\,\mathrm{ms}$（按 $z_a$、$z_b$ 与反射几何折算），
  归一幅度 $0.63/0.72/0.28$；单帧虚警率 1%，门限 $\gamma=4.59\sigma_n$。
  $\Delta_b=1.0\,\mathrm{ms}$、$\Delta_p=0.5\,\mathrm{ms}$。
- 误差预算的信噪比工作点取 `OP_ESN0`＝22 dB（误锁比例归零的最低一档），
  使“检测误差”一项只反映正确锁定时的时延精度。
- 运算量模型（`run_efficiency`）：角度网格由 $\varepsilon_\theta=\varepsilon_t/|\partial T/\partial\theta_0|$
  换算，不计三角函数与内存访问的实际代价差异。
- 蒙特卡洛每点 400 次（检测/基线）、每点 400 次（深度区间为确定性扫掠），
  随机种子固定为 2024，结果可复现。总运行时间约 15 s。

## 各图的读数口径

- `sim_first_arrival.pdf`(b) 与 `sim_error_budget.pdf` 的检测项**只用正确锁定**
  （$|e|\le400\,\mu\mathrm{s}$）的首达径样本；误锁比例在 (c) 中单列。若把误锁样本计入 RMS，
  低信噪比段的数值会被拉高一个量级，掩盖正确锁定时的精度。
- `sim_first_arrival.pdf`(b) 只画首达径的 RMS/偏差与最大峰的偏差；首达径的 RMS 与
  偏差只统计正确锁定（$|e|\le400\,\mu\mathrm{s}$）的样本，误锁比例在 (c) 中单列。
  最大峰的偏差**不**做该剔除：它锁定的就是最强反射径，偏差是结构性偏差，
  剔除后图 (b) 反而看不到“最大峰始终偏大”这一事实。
- `sim_error_budget.pdf` 的八项为“只开一项”的结果，**不可相加**：常声速与跨海域
  失配是互斥的模型选择，同时计入没有物理意义。可比子集的均方根合成为
  $0.23\,\mathrm{m}$，全开实测为$0.30$–$0.31\,\mathrm{m}$，同量级即为合理。

## 替换为实测参数

1. 把 `profile_munk` 换成读取实测剖面的函数（返回 `(s, d)` 插值结果即可）；
2. 改 `CONFIG` 中的 `za`、`zb`、`R_list`、`sigma_t`、`p_late`；
3. 改 `DET` 中的 `delays`、`amps`、`bp`、`tp`、`pfa_frame`（须与实测前导一致）；
4. 重跑脚本，图与正文数值需同步更新——正文中的绝对值均以当前脚本输出为准，
   不可直接沿用。改参数前须注意两点：剖面必须覆盖 $z_a$ 至 $z_b$，否则
   `discretize` 会取到剖面之外的声速；`delays` 与 `amps` 改动后门限对应的
   交叉信噪比与失败模式占比都会整体平移，须重新扫描 $E_s/N_0$。
