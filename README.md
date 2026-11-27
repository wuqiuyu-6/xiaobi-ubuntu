# arm-pc-sim

在电脑上跑 CtrBoard 那套六轴机械臂的重力补偿，同时提供一条
"用达妙 USB-CAN 直接读电机角度"的实时链路。

两条链路共用固件自己的模型：**不重写算法，直接把固件源码编译到 PC**。

```
             ┌──────────────────────────────┐
  USB-CAN ──▶│ can/read_angle.py            │
  适配器      │  ├─ DM_Device SDK 读状态      │──▶ pos (rad)
             │  └─ gravity_bridge.py        │──▶ tau (N·m)
             └──────────────────────────────┘
                          │
                          ▼
             ┌──────────────────────────────┐
             │ gravity/libgravity.so        │
             │ = 3-20-new-controller-arm/   │
             │   User/gravity/*.c 原样编译   │
             └──────────────────────────────┘
```

## 文档

- **[使用说明.md](使用说明.md)** —— 完整使用手册（推荐从这里开始）
- **[Windows复刻指南.md](Windows复刻指南.md)** —— 在干净的 Windows 机器上从零跑起来（含踩坑对照表）
- [can/README.md](can/README.md)：读取器细节与权限
- [gravity/README.md](gravity/README.md)：模型来源与验证
- [legacy/README.md](legacy/README.md)：历史方案

## 快速开始

```bash
# 1. 编固件重力模型（只需一次）
cmake -S gravity -B gravity/build && cmake --build gravity/build

# 2. 读电机角度
python3 can/read_angle.py --list                  # 适配器在不在
python3 can/read_angle.py --id 0x04 --query       # 读 ID 0x04 的角度
python3 can/read_angle.py --id 0x04 --query --gravity   # 顺便算重力补偿力矩
python3 can/read_angle.py --scan                  # 扫描 1..8 哪些电机在应答

# 3. 不接硬件也能算六轴重力（任意姿态）
python3 gravity/calc.py --zero                    # 零点姿态
python3 gravity/calc.py --q "0,-1.2,-0.9,0.8,0.3,0"
```

## 目录

| 路径 | 内容 | 状态 |
|---|---|---|
| `can/` | 实时读取：角度、扫描、接重力模型 | ✅ 实机验证（ID 0x04） |
| `gravity/` | 固件重力模型编译成 `.so` + CLI | ✅ 零位对基准 7.4e-8 N·m |
| `tests/` | 当前路径的测试（解码、重力基准） | ✅ 全过 |
| `legacy/` | 早期方案：UART 串口工具、旧 USB2CAN 帧格式实验 | 保留备查，不参与主流程 |
| `vendor/` | `motorbridge` 等 Python 依赖（已 vendored，不用 pip） | — |

## 依赖

- Python 3.12（vendored wheel 的 ABI）、`pyserial`（只在 legacy 里用）
- `libusb-1.0-0`（Linux 系统自带；Windows 用 `can/lib/libusb-1.0.dll`）
- CMake + gcc（只用来编 `gravity/` 和 `legacy/c-uart/`）
- 达妙 `DM_Device SDK`：`can/lib/libdm_device.so`（已放在仓库里）

## 文档

- [can/README.md](can/README.md)：读取器的用法、权限、排查
- [gravity/README.md](gravity/README.md)：模型来源、输入口径、验证结果
- [legacy/README.md](legacy/README.md)：历史方案为什么保留、怎么跑
