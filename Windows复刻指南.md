# 在 Windows 上从零跑起来（复刻指南）

本文记录的是**一台干净 Windows 机器克隆本仓库后，要怎么做才能读角度、算重力、给电机出力**。
照着从上往下做即可，每一步都有"怎么判断成功"。

写这份文档时的实测环境：

| 项 | 版本 |
|---|---|
| 系统 | Windows 10/11 x64 |
| Python | 3.10.9 x64（`py -3.10`） |
| 编译器 | VS Build Tools 2022 17.14 / MSVC 19.44（备选：MSYS2 UCRT64 gcc 15.2.0） |
| CMake | 4.2.3（生成器 `Visual Studio 17 2022`） |
| Windows SDK | 10.0.26100.0 |
| motorbridge | 0.6.1（`cp310-win_amd64` 轮子） |
| 适配器 | DM-USB2FDCAN（`34b7:6877`），5 台电机应答，J5 线拔掉 |

---

## 0. 先搞清楚会踩的五个坑

这五个是 Windows 独有的，Linux 上不会遇到，**先看一遍能省很多时间**：

| # | 现象 | 真正原因 |
|---|---|---|
| 1 | `ModuleNotFoundError: motorbridge` 或 `WinError 193 不是有效的 Win32 应用程序` | `vendor/` 里自带的 motorbridge 是 **Linux** 轮子（只有 `libmotor_abi.so`），Windows 用不了 |
| 2 | `CallError: load DM_Device SDK failed: ...\dm_device.dll` | `dm_device.dll` **延迟加载**同目录的 `libusb-1.0.dll`，Windows 只按 `PATH` 找这个依赖，光设 `MOTOR_DM_DEVICE_LIB` 不够 |
| 3 | gcc 编译**静默退出**（`exit 1`，一个字的报错都没有） | `cc1.exe` 找不到依赖 DLL（`0xC0000135`），因为 `C:\msys64\ucrt64\bin` 不在 `PATH` 里 |
| 4 | `gravity.dll not found` / `libgravity.dll not found` | 还没编译；或者编译器不同产物名不同（MSVC → `gravity.dll`，MinGW → `libgravity.dll`） |
| 5 | MSVC 编译报 `LINK : fatal error LNK1181: 无法打开输入文件"m.lib"` | `CMakeLists.txt` 里写死了 `-lm`，而 MSVC 没有独立的 libm（数学函数已并入 CRT）。见第 8 节 ④ |

还有一个不是坑但容易搞错：**PATH 上的 `python` 可能是 3.9**，而 `motorbridge` 要求 **≥3.10**，且没有 3.9 的 Windows 轮子。

---

## 1. 环境检查（一条命令看清缺什么）

在 PowerShell 里跑：

```powershell
# Python 有哪些版本
py -0p

# 工具链
foreach ($c in 'cmake','ninja','gcc','cl') {
    $p = Get-Command $c -ErrorAction SilentlyContinue
    if ($p) { "$c -> $($p.Source)" } else { "缺 $c" }
}

# 编译产物和依赖是否已在仓库里
Test-Path can\lib\dm_device.dll, can\lib\libusb-1.0.dll
Test-Path gravity\build\gravity.dll, gravity\build\libgravity.dll
```

**判定标准**：

- `py -0p` 里要有 `-V:3.10` 或更高
- `gcc` 或 `cl` 至少有一个（都没有 → 第 3 步装一个）
- 两个 `can\lib\*.dll` 必须都是 `True`（随仓库提供，不用自己下）

---

## 2. 换掉 Linux 版依赖（必做，一次）

仓库为了"不污染系统 Python"，把 `motorbridge` 直接 vendored 进 `vendor/` 了。但**轮子是分平台的**，Linux 那份到 Windows 上必然失败。

```powershell
cd D:\work3\xiaobi-ubuntu

# 先把 Linux 那份删干净（关键！留着 libmotor_abi.so 会优先被加载，继续报 WinError 193）
Remove-Item -Recurse -Force vendor\motorbridge, vendor\motorbridge-0.6.1.dist-info

# 装 Windows 版（会自动带 motor_abi.dll）
py -3.10 -m pip install --target vendor --upgrade --no-cache-dir motorbridge
```

**验证**：

```powershell
Get-ChildItem vendor\motorbridge\lib
# 必须看到 motor_abi.dll（约 660 KB），并且没有 libmotor_abi.so
```

> 为什么用 `--target vendor` 而不是 `pip install`：项目脚本会把 `vendor/` 插到 `sys.path` 最前面，
> 装到系统里没用，还会被 vendor 里的旧版本盖住。

---

## 3. 编译重力模型（必做，一次）

固件的 C 源码在 `gravity/model/`，要编成 Windows 的 DLL。**两条路线选一条**，产物功能完全一样，
只是编译器和文件名不同。

### 路线 A：VS Build Tools 2022（推荐，产物 `gravity.dll`）

安装时只勾「使用 C++ 的桌面开发」就够（约 3 GB）。装完先确认能看到：

```powershell
& 'C:\Program Files (x86)\Microsoft Visual Studio\Installer\vswhere.exe' -latest -property displayName
# 期望：Visual Studio 生成工具 2022
```

编译：

```powershell
cd D:\work3\xiaobi-ubuntu

# 换生成器必须先删旧缓存，否则 Ninja/GCC 的设置还在，会报奇怪的错
Remove-Item -Recurse -Force gravity\build

cmake -S gravity -B gravity/build -G "Visual Studio 17 2022"
cmake --build gravity/build --config Release
```

产物：

```
gravity\build\gravity.dll              ← 模型本体
gravity\build\Release\gravity-cli.exe  ← 命令行版（VS 生成器把 exe 放进 Release 子目录）
```

编译时会刷一堆 `warning C4819: 该文件包含不能在当前代码页(936)中表示的字符`——那只是源码里的
中文注释，**不影响结果**，可以忽略。

> 如果报 `LINK : fatal error LNK1181: 无法打开输入文件"m.lib"`，说明 `CMakeLists.txt` 还是旧版：
> MSVC 没有独立的 libm。修法见第 8 节 ④。

### 路线 B：MSYS2 gcc（没装 VS 时的退路，产物 `libgravity.dll`）

前提：装了 MSYS2（`C:\msys64`），里面有 `ucrt64` 那一套。

```powershell
$env:PATH = 'C:\msys64\ucrt64\bin;' + $env:PATH        # 关键！否则 cc1.exe 起不来，gcc 静默失败

Remove-Item -Recurse -Force gravity\build              # 同上，换生成器要清缓存
cmake -S gravity -B gravity/build -G Ninja -DCMAKE_C_COMPILER=C:/msys64/ucrt64/bin/gcc.exe
cmake --build gravity/build
```

产物：

```
gravity\build\libgravity.dll      ← 模型本体（注意有 lib 前缀）
gravity\build\gravity-cli.exe     ← 命令行版，stdin 喂 6 个角度，stdout 出 6 个力矩
```

### 两条路对比

| | 路线 A（MSVC） | 路线 B（MinGW gcc） |
|---|---|---|
| 要装什么 | VS Build Tools 2022（约 3 GB） | MSYS2 |
| 产物名 | `gravity.dll` | `libgravity.dll` |
| 编译开关 | `/O2 /W3` | `-O2 -fPIC -Wall -Wextra` |
| 额外注意 | 不能链 `m` 库（第 8 节 ④） | `ucrt64\bin` 必须在 PATH |
| 我用的是 | ✅ 当前仓库里这份 | 备用 |

`gravity_bridge.py` 两个文件名都会找，**不用改代码**；`使用说明.md` 和固件那边默认写的是
`gravity.dll`，所以路线 A 更省心。

> `v1 gravity sources not found, building v2 only` 是正常的：v1 要用到另一个仓库
> `3-20-new-controller-arm`，本机没有就只编 v2（默认模型）。

---

## 4. 离线自检（不接硬件，先确认模型是对的）

```powershell
py -3.10 gravity\calc.py --zero
```

应该看到六轴力矩，其中 **J0 必须是 0**（底座那根是竖直轴，不承受重力）：

```
J0  +0.0000
J1  +1.0153
J2  -1.0412
J3  +0.0128
J4  -0.0345
J5  +0.0000
```

再跑测试：

```powershell
py -3.10 tests\test_gravity_so.py
py -3.10 tests\test_dm4310.py
```

期望：`PASS: v2 model valid ...`，以及 dm4310 的 4 条 PASS。
（如果没编 v1，会出现 `SKIP: v1 libraries not built`，正常。）

---

## 5. 接硬件

1. 插上 DM-USB2FDCAN（USB 转 CAN 适配器）
2. 用 [Zadig](https://zadig.akeo.ie/) 给它装 **WinUSB** 驱动（Options → List All Devices → 选中适配器 → Install Driver）
3. 电机上电，CAN 线接好：**1 Mbps、经典 CAN、两端各一个 120 Ω 终端电阻**、CANH/CANL 不要接反

验证适配器和总线：

```powershell
py -3.10 can\read_angle.py --list      # 期望：adapter opened: usb2canfd channel 0
py -3.10 can\read_angle.py --scan      # 期望：[hit] id=0x01 ... 逐个应答
```

`--scan` 的输出长这样才算通：

```
[hit] id=0x01 J0 pos=+0.26684 rad ... status=0 age=1ms
...
5 motor(s) answered: 0x01, 0x02, 0x03, 0x04, 0x05
```

**判定要点**：`age` 应该是几毫秒（超过 200 ms 说明丢帧）；`status=0` 是失能（安全），`1` 是使能，`≥8` 是故障。

---

## 6. 日常使用

> 本机的第五轴（`0x06`，末端滚转）线是拔掉的，所以所有命令都带 `--fixed "5=-1.5455"`：
> 该轴不查询、不使能、不发指令，只在模型里用固定角度参与计算。
> **哪天把线接回来，把这些 `--fixed` 删掉。**

```powershell
# 只读：角度 + 实时重力力矩
py -3.10 can\read_angle.py --all --query --gravity --fixed "5=-1.5455"

# 空跑：只看会出多大力，绝对不碰电机
py -3.10 can\hold_arm.py --fixed "5=-1.5455" --duration 5

# 符号测试（第一次真出力，手扶住！--no-home 防止整臂跑回零点）
py -3.10 can\hold_arm.py --enable --no-home --test 2:-0.3 --duration 3 --fixed "5=-1.5455"
py -3.10 can\hold_arm.py --enable --no-home --test 2:+0.3 --duration 3 --fixed "5=-1.5455"

# 半力度"变轻"，然后满力度
py -3.10 can\hold_arm.py --enable --no-home --scale 0.5 --fixed "5=-1.5455"
py -3.10 can\hold_arm.py --enable --no-home --fixed "5=-1.5455"

# 锁定当前姿势（松手不掉，推了会弹回）
py -3.10 can\hold_arm.py --enable --no-home --mode lock --fixed "5=-1.5455"
```

安全要点：

- **不加 `--enable` 绝不会发指令**，只有打印
- 加了 `--enable` 默认会先**上电归零**（整条手臂会动），不想动就加 `--no-home`
- `Ctrl+C` 退出时会先降力矩 0.2 s 再失能；**失能后手臂自由落体，要扶住**
- 第一次一定 `--scale 0.5`；发现手臂变沉或加速下坠，立刻 `Ctrl+C`
- 力矩符号没验证前，先做第 6 节的符号测试；反了就给正式命令加 `--invert 2`

---

## 7. 报错对照表

| 报错 / 现象 | 原因 | 处理 |
|---|---|---|
| `WinError 193 不是有效的 Win32 应用程序` | vendor 里是 Linux 轮子 | 做第 2 步 |
| `load DM_Device SDK failed: ...dm_device.dll` | `libusb-1.0.dll` 找不到 | 把 `can\lib` 加进 `PATH`（本仓库的脚本已自动加；旧代码需手动 `$env:PATH = "$PWD\can\lib;$env:PATH"`） |
| `IndexError: 4`（在 `abi.py` 的 `parents[4]`） | motorbridge 被装到太浅的目录 | 装到 `vendor/` 或正常 `site-packages`，别装到 `D:\x\y` 这种两层路径 |
| gcc 无任何输出、`exit 1` | `cc1.exe` 依赖缺失 | `$env:PATH = 'C:\msys64\ucrt64\bin;' + $env:PATH` 再编 |
| `gravity*.dll not found` | 没编译 / 名字不对 | 第 3 步；或显式 `--gravity-lib gravity\build\gravity.dll` |
| `LNK1181: 无法打开输入文件"m.lib"` | MSVC 没有独立的 libm | 按第 8 节 ④ 改 `CMakeLists.txt` |
| `no DM_Device SDK device found` | 适配器没插好 / 被 DMTool 占用 / 驱动不对 | 关掉 DMTool；用 Zadig 重装 WinUSB |
| 能开适配器但 `no feedback received` | 总线上没有帧 | 电机上电；加 `--query`；查 CAN 波特率和 CANH/CANL |
| `--query` 也没回应 | 接线 / 供电 / 终端电阻 | 先 `--scan` 看有没有任何 id 应答 |
| `status=8 FAULT` 偶发 | 过压保护，快速拖动时常见 | 慢点拖；检查电源能否吸收回馈 |
| 手臂抖动、松手就飘 | free 模式 `kp=0`，本来就不保持位置 | 要停住用 `--mode lock` |

---

## 8. 本仓库为 Windows 做的四处改动

如果是从 `origin` 重新克隆的干净代码，**这四处需要手动打上**（当前工作区已包含）：

**① `can/read_angle.py`、`can/hold_arm.py`** —— 让 SDK 能找到 `libusb-1.0.dll`：

```python
if sys.platform.startswith("win") and LIB.parent.is_dir():
    os.add_dll_directory(str(LIB.parent))
    os.environ["PATH"] = str(LIB.parent) + os.pathsep + os.environ.get("PATH", "")
```

**② `can/gravity_bridge.py`** —— 兼容 MinGW 的产物名：

```python
names = (f"{stem}.dll", f"lib{stem}.dll", f"lib{stem}.so", f"lib{stem}.dylib")
```

**③ `gravity/CMakeLists.txt`** —— MSVC 下不能链 `m`（否则 `LNK1181: m.lib`）。
四处 `target_link_libraries` 都要包一层：

```cmake
if(NOT MSVC)
    target_link_libraries(${target} PRIVATE m)
endif()
```

（`add_gravity_lib` 里那处、`gravity_v1`、`gravity_cad`、以及 `gravity-cli` 那处。）

**④ `vendor/`** —— 换成 Windows 轮子（第 2 步，不要提交回仓库，否则 Linux 上又坏）

---

## 9. 完整核对清单

复制到记事本，做完一项打个勾：

- [ ] `py -0p` 有 3.10 或更高
- [ ] `vendor\motorbridge\lib\motor_abi.dll` 存在，`libmotor_abi.so` 已删
- [ ] `can\lib\dm_device.dll` + `libusb-1.0.dll` 都在
- [ ] `gravity\build\gravity.dll`（MSVC）或 `gravity\build\libgravity.dll`（MinGW）存在
- [ ] `py -3.10 gravity\calc.py --zero` 出来 J0 = 0、J1 ≈ 1.015、J2 ≈ −1.041
- [ ] `tests\test_gravity_so.py` 全 PASS
- [ ] Zadig 装了 WinUSB 驱动
- [ ] `read_angle.py --list` 打印 `adapter opened`
- [ ] `read_angle.py --scan` 有 `[hit]`，`age` 几毫秒
- [ ] 符号测试确认方向（错就加 `--invert 2`）
