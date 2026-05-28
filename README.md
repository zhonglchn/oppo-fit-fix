# 已测试
- oppo健康fit文件导入到IGPSPORT


# OppoFitFix

> OPPO 健康 FIT 修复工具 — 让骑行/运动记录顺利导入 iGPSport、Garmin Connect

把 **OPPO 健康** 导出的 `.fit` 文件，转换成各平台能正常识别的格式。

**建议 GitHub 仓库名：** `oppo-fit-fix`

修复内容主要包括：

- 调整消息顺序（`record` 在 `session` 之前）
- 补全 `activity`、计时开始/结束 `event`、`device_info`
- 使用 Garmin 标准 14 字节文件头
- 过滤无效 GPS 坐标（如 ±180° 占位点）

---

## 一、你需要准备什么

| 项目 | 说明 |
|------|------|
| 电脑 | macOS / Windows / Linux 均可（你当前是 Mac） |
| Python | **3.10 或以上**（推荐 3.11、3.12、3.13） |
| 源文件 | OPPO 健康导出的 `.fit` 文件 |

### 检查是否已安装 Python

打开 **终端**（Mac：`应用程序` → `实用工具` → `终端`），输入：

```bash
python3 --version
```

若显示类似 `Python 3.13.x` 即表示已安装。若提示找不到命令，请先安装 Python：

- 官网：https://www.python.org/downloads/
- 或 Mac 用 Homebrew：`brew install python`

---

## 二、第一次部署（只需做一次）

以下命令假设项目放在 `~/Work/fitfix`，请按你的实际路径修改。

### 1. 进入项目目录

```bash
cd ~/Work/fitfix
```

### 2. 创建虚拟环境（隔离依赖，不影响系统）

```bash
python3 -m venv .venv
```

执行后目录里会出现 `.venv` 文件夹。

### 3. 激活虚拟环境

**macOS / Linux：**

```bash
source .venv/bin/activate
```

激活成功后，命令行前面会出现 `(.venv)` 字样。

**Windows（命令提示符）：**

```cmd
.venv\Scripts\activate.bat
```

**Windows（PowerShell）：**

```powershell
.venv\Scripts\Activate.ps1
```

### 4. 安装依赖

```bash
pip install -r requirements.txt
```

等待安装完成即可（主要依赖 `fit-tool`）。

> **说明：** 以后每次新开一个终端窗口，都要先 `cd` 到项目目录，再执行一次 `source .venv/bin/activate`，才能运行脚本。

---

## 三、目录里有什么

```
fitfix/
├── fix_oppo_fit.py      # 主程序（修复脚本）
├── requirements.txt     # Python 依赖列表
├── README.md            # 本说明文件
├── .venv/               # 虚拟环境（运行第二步后生成）
├── Cycling_xxx.fit      # 你的 OPPO 原始文件（示例）
└── Cycling_xxx_igps.fit # 修复后的文件（运行脚本后生成）
```

---

## 四、使用步骤

### 前置：每次使用前

```bash
cd ~/Work/fitfix
source .venv/bin/activate
```

---

### 场景 1：修复单个文件（最常用）

把 OPPO 导出的 `Cycling_20260503_134750.fit` 放在本目录，执行：

```bash
python fix_oppo_fit.py Cycling_20260503_134750.fit --format fit
```

**生成文件：** `Cycling_20260503_134750_igps.fit`  
→ 用 **iGPSport 网页** 导入这个 `*_igps.fit` 即可。

若希望同时生成 FIT、TCX、GPX 三种格式：

```bash
python fix_oppo_fit.py Cycling_20260503_134750.fit --format all
```

---

### 场景 2：批量修复整个文件夹（推荐）

把所有 **原始** `.fit` 放进 `fitfix` 目录，然后：

```bash
python fix_oppo_fit.py --dir . --format fit
```

- 会处理当前目录下所有 `.fit`
- **自动跳过** 已修复的文件（文件名带 `_igps` 或 `_fixed` 的不会重复处理）
- 结束时显示：`完成：成功 X，失败 Y，共 Z`

指定其他目录示例：

```bash
python fix_oppo_fit.py --dir ~/Downloads/oppo_fit --format fit
```

---

### 场景 3：一次指定多个文件

```bash
python fix_oppo_fit.py 文件A.fit 文件B.fit 文件C.fit --format fit
```

或使用通配符（Mac / Linux）：

```bash
python fix_oppo_fit.py Cycling_*.fit --format fit
```

---

### 场景 4：自定义输出文件名

仅适用于 **单个** 文件：

```bash
python fix_oppo_fit.py Cycling_20260503_134750.fit -o 我的骑行_修复 --format fit
```

会生成：`我的骑行_修复.fit`

---

## 五、命令参数说明

| 参数 | 含义 | 示例 |
|------|------|------|
| `文件.fit` | 要修复的源文件，可写多个 | `python fix_oppo_fit.py a.fit b.fit` |
| `--dir 目录` | 批量处理该目录下所有 `.fit` | `--dir .` |
| `--format fit` | 只输出 FIT（推荐，体积小） | `--format fit` |
| `--format tcx` | 只输出 TCX | `--format tcx` |
| `--format gpx` | 只输出 GPX | `--format gpx` |
| `--format all` | 同时输出 FIT + TCX + GPX（默认） | `--format all` |
| `--suffix _igps` | 输出文件名后缀（默认 `_igps`） | `--suffix _fixed` |
| `--keep-laps` | 保留 OPPO 原始多圈（默认合并为单圈） | `--keep-laps` |
| `-o 名称` | 自定义输出名（仅单文件） | `-o 输出名` |
| `-h` / `--help` | 查看帮助 | `python fix_oppo_fit.py -h` |

---

## 六、输出文件命名规则

| 源文件 | 默认输出（`--format fit`） |
|--------|---------------------------|
| `Cycling_20260503_134750.fit` | `Cycling_20260503_134750_igps.fit` |
| `Ride.fit` | `Ride_igps.fit` |

使用 `--format all` 时还会额外生成：

- `*_igps.tcx`
- `*_igps.gpx`

---

## 七、导入 iGPSport

1. 打开 iGPSport 网页端 → **导入数据**
2. 选择修复后的文件：
   - **优先：** `*_igps.fit`（你已验证可用）
   - 若 FIT 不行，再试 `*_igps.tcx` 或 `*_igps.gpx`
3. 上传后检查轨迹、距离、时间是否正常

---

## 八、运行成功的样子

终端里类似下面即表示成功：

```
共 2 个文件待处理

✓ Cycling_20260424_135558.fit
  4627 点 | 6327 m | 2026-04-24T05:55:59Z ~ 2026-04-24T07:13:05Z
  → Cycling_20260424_135558_igps.fit
✓ Cycling_20260503_134750.fit
  15463 点 | 61289 m | 2026-05-03T05:47:51Z ~ 2026-05-03T10:05:39Z
  → Cycling_20260503_134750_igps.fit

完成：成功 2，失败 0，共 2
```

---

## 九、常见问题

### 1. 提示 `command not found: python`

改用：

```bash
python3 fix_oppo_fit.py ...
```

### 2. 提示 `No module named 'fit_tool'`

说明虚拟环境未激活或依赖未安装，请重新执行：

```bash
cd ~/Work/fitfix
source .venv/bin/activate
pip install -r requirements.txt
```

### 3. 提示 `请指定至少一个 .fit 文件`

需要至少提供一种输入方式：

- 写上文件名：`python fix_oppo_fit.py xxx.fit`
- 或指定目录：`python fix_oppo_fit.py --dir .`

### 4. 批量时把已修复的文件又处理了一遍

请确认使用的是 **最新版** `fix_oppo_fit.py`。新版本会自动跳过 `*_igps.fit`、`*_fixed.fit`。

若之前误生成了 `*_igps_igps.fit`，可直接删除，只保留一份 `*_igps.fit` 用于导入。

### 5. Mac 提示无法打开 / 权限问题

在终端对源文件取消只读（如有需要）：

```bash
chmod u+w *.fit
```

### 6. 某个文件修复失败

终端会显示 `✗ 文件名: 错误原因`。常见原因：

- 文件不是 OPPO 导出的活动 FIT
- 文件损坏或没有轨迹数据

---

## 十、快速命令备忘

```bash
# 进入项目并激活环境（每次新开终端都要做）
cd ~/Work/fitfix
source .venv/bin/activate

# 修复单个文件，只生成 FIT
python fix_oppo_fit.py 你的文件.fit --format fit

# 批量修复当前目录所有 OPPO 原始 fit
python fix_oppo_fit.py --dir . --format fit
```

---

## 十一、从 OPPO 健康导出 FIT（参考）

1. 打开 OPPO 健康 App
2. 进入对应运动记录
3. 选择 **导出** / **分享** → 导出为 `.fit`（以 App 实际菜单为准）
4. 将文件传到电脑，放入 `fitfix` 目录
5. 按上文命令修复后，再导入 iGPSport

---

如有问题，把终端里的 **完整报错** 和 **源文件名** 记下来，便于排查。
