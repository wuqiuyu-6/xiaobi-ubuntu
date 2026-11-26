# 固件重力模型（PC 版）

这里**没有重写任何算法**：三个 C 文件直接从
`../3-20-new-controller-arm/User/gravity/` 拿来编译，一个字节都没改。

```
gravity_comp.c        角度映射 + DH 正解 + 重力矩
gravity_math.c        4x4 矩阵运算
gravity_identified.c  J2/J3 静态辨识修正
gravity_config.h      DH / 质量 / 质心 / 编码器映射（唯一真源）
```

## 构建

```bash
cmake -S gravity -B gravity/build
cmake --build gravity/build
```

产物：

| 文件 | 说明 |
|---|---|
| `build/libgravity.so` | 与固件当前配置一致（含 J2/J3 辨识修正） |
| `build/libgravity_cad.so` | `GRAVITY_IDENTIFIED_ENABLE=0`，纯 CAD 模型，用于和文档基准对账 |
| `build/gravity-cli` | 命令行：stdin 每行 6 个编码器角，stdout 输出 6 个力矩 |

固件换了目录就传 `-DFIRMWARE_DIR=/path/to/3-20-new-controller-arm`。

## 用法

### 六轴一起算

```bash
python3 gravity/calc.py --zero                                # 关节映射零点
python3 gravity/calc.py --q "0,-1.2,-0.9,0.8,0.3,0"           # 任意姿态
python3 gravity/calc.py --q-file poses.txt                    # 每行一个姿态
printf "0 -1.54 -1.66 1.52 0 0\n" | python3 gravity/calc.py   # stdin
python3 gravity/calc.py --q "..." --cad                       # 纯 CAD 模型
python3 gravity/calc.py --q "..." --csv out.csv
```

输出是六行表格（编码器角 / 模型角 / 补偿力矩），多姿态时输出矩阵。

### 命令行

```bash
echo "0 -1.54 -1.66 1.52 0 0" | ./gravity/build/gravity-cli

# Python
python3 -c "
import sys; sys.path.insert(0,'can')
from gravity_bridge import GravityModel
m = GravityModel()
print(m([0,-1.54,-1.66,1.52,0,0]))
"
```

## 输入口径（重要）

传的是**编码器角**，即固件里的 `motor[i].para.pos`，不是模型角 `q`。
`GravityComp_Calculate()` 内部自己做 `q = position_sign*(enc - encoder_zero) + offset`。
CAN 读到的 `state.pos` 正好是同一个量，可以直接喂。

## 移植完整度

逐文件对账见 [移植对照.md](移植对照.md)：算法层 100% 原样编译，控制层搬了两种控制律，
保护层只搬了一半（搬了固件里关闭的力矩限幅，漏了启用的位置限位和掉线检测）。

## 验证结果

`tests/test_gravity_so.py`：

- 零位（编码器 = `GRAVITY_JOINT_MAP` 的零点）复现文档基准
  `models/hevrobot_firmware_conversion.json` 的 `zero_pose_compensation_Nm_before_gain`，
  最大偏差 **7.4e-8 N·m**（float32 精度量级）
- 辨识修正只动 J2/J3，且不超过配置的 0.40 / 0.15 N·m 限幅
- 几何自检：绕竖直轴转 J1 不改变任何重力力矩，J1 自身力矩为 0；弯 J2 时 J2 力矩响应
