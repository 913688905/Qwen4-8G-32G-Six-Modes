# RC2 复现指南 · 从下载到自己跑出一组对照

**只想核对视频数字，做第 1 步就够了。** 想知道自己的电脑快不快，再做第 2、3 步。可以做同机成对测试的④见第 4 步。第 1 步只核对原始附件。第 2 步起可使用 main 的兼容修正版，推理配置和历史数据沿用 [v2.0.0-rc.2](https://github.com/913688905/Qwen4-8G-32G-Six-Modes/releases/tag/v2.0.0-rc.2)。

<a id="py080"></a>
## ②④ 启动时报 unverified Basalt interpreter

原始 RC2 只识别验收机生成的启动器。main 新增对标准 Windows x64 启动器的支持。若按原说明创建的 `py080` 符合[完整哈希表](../v2/Qwen4Local-RC2/NOTICE.md)，可继续使用，无需重新下载模型、引擎或重建环境。

**新用户** 下载 [main 源码 ZIP](https://github.com/913688905/Qwen4-8G-32G-Six-Modes/archive/refs/heads/main.zip)，解压至无空格的本地路径，进入其中的 `v2` 目录，按第 2 步配置。第 1 步的校验值只适用于原始附件。

**已安装原始 RC2 的用户** 先停止自己启动的服务，备份下面四个文件。从同一份修正版的 `v2` 目录复制到原安装中相同的相对位置。安装根目录是并排放着 `Qwen4Local-RC2` 和 `reproduce` 的目录。保留 `artifacts`、`runtime`、`.venv` 以及自己的设置。

- `Qwen4Local-RC2/src/basalt_release.py`
- `Qwen4Local-RC2/NOTICE.md`
- `Qwen4Local-RC2/MANIFEST.json`
- `reproduce/replay.py`

在原安装的 `Qwen4Local-RC2` 目录打开 PowerShell，运行 `py -3.11 -I -B ..\reproduce\replay.py`，再按 [NOTICE 的启动前检查](../v2/Qwen4Local-RC2/NOTICE.md) 验证引擎和启动器。前一项只检查包内文件。两项都通过后，按第 3 步分别测②④。如果遇到 `Wrong RC2 manifest` 或文件变动提示，先检查上面四个文件是否来自同一份源码。

## 1　不用显卡，先重算视频里的数字

需要 Python 3.11。把 [原始 RC2 压缩包](https://github.com/913688905/Qwen4-8G-32G-Six-Modes/releases/download/v2.0.0-rc.2/Qwen4Local-20261219-rc2-repro-v6.zip) 和 [只读计算示例 verify_rc2.py](verify_rc2.py) 放在同一个空目录。点开示例文件后用 **Download raw file** 保存。也可以从本仓库 main 的 `docs` 目录复制该文件。原始压缩包和标签保持发布时的内容，示例是后补的独立文件。

在这个目录打开 PowerShell。示例只读本地数据，不解压到磁盘、不下载依赖、不运行模型。

```powershell
py -3.11 -I -B .\verify_rc2.py
if ($LASTEXITCODE -ne 0) { throw "Check the RC2 download" }
```

第一行开头应为 `Release ZIP SHA-256 and CRC OK (106 files)`，之后应得到下表。若校验失败，请检查文件名和[校验值](https://github.com/913688905/Qwen4-8G-32G-Six-Modes/releases/download/v2.0.0-rc.2/Qwen4Local-20261219-rc2-repro-v6.zip.sha256)。GitHub 的 Source code 含整个仓库，不能拿来核对这个 ZIP 的哈希。

| 影片中的实验 | 同组总耗时 | 少用时间 | 单独看的指标 |
| --- | ---: | ---: | --- |
| ③ 128K 纯文字，448 → 320 MiB | 75.500 → 63.813 秒 | 15.48% | 长题首 token 53.281 → 41.937 秒 |
| ④ 128K 纯文字，1,152 → 320 MiB | 51.547 → 42.172 秒 | 18.19% | 长题首 token 25.938 → 17.985 秒 |
| 封面举例，③ 七项图文 | 42.453 → 39.655 秒 | 6.59% | 生成速率 76.413 → 76.352 tok/s |

前两行分别将 [逐项记录](../v2/reproduce/paired-requests.json) 里的 `walk、plan、key、math、story` 五项秒数相加，再和 [matched.csv](../v2/Qwen4Local-RC2/results/matched.csv) 对账。`key` 输入为 102,030 token。百分比按 `(原耗时 − 新耗时) / 原耗时 × 100%` 算，不含启动。第三行取 CSV 中的 `s3_base_d` 与 `s3_320_d`，查找输入为 20,430 token。**生成速率只描述生成阶段，读入长文也要花时间。** 所以七项总耗时可以下降，生成速率几乎不变。

这些是原机各一轮的实测记录。重算可以得到相同数字，换机实跑取决于硬件、引擎、输出和负载。上期的 **185.9 tok/s** 是旧④的 M03 单题。RC2 没有保留完全同条件的该题成绩。

## 2　把离线自检和真机依赖分开准备

**选择一个入口。** 下列解压命令用于原始附件，若要用②④，请先阅读[兼容修正](#py080)。请选择不含空格的本地路径，若 `rc2` 已存在请另选空目录。下载整个仓库的用户也可以跳过解压，直接进入 `v2` 并把下面的 `$check` 设为 `(Resolve-Path ..\docs\verify_rc2.py).Path`。

```powershell
$check = (Resolve-Path .\verify_rc2.py).Path
if (Test-Path -LiteralPath .\rc2) { throw "Choose a fresh directory" }
py -3.11 -I -B -m zipfile -e .\Qwen4Local-20261219-rc2-repro-v6.zip .\rc2
if ($LASTEXITCODE -ne 0) { throw "Extraction failed" }
Set-Location .\rc2
```

现在应看到 `Qwen4Local-RC2`、`reproduce` 两个目录。接下来的命令均在同一个 PowerShell 窗口运行。

```powershell
Set-Location .\Qwen4Local-RC2
py -3.11 -I -B ..\reproduce\replay.py
py -3.11 -I -B ..\reproduce\replay.py --case lookup --mode 4
```

看到 `90 files OK` 和 `14 historical route records` 说明框架清单、题目和记录检查通过。106 是整个发布包的文件数量。这里不加 `--run`，只预览题组。可按[安装说明](../v2/Qwen4Local-RC2/README.md)新建独立的 Python 3.11 x64 环境、安装依赖并运行 `smoke.py`，57 项使用模拟模型的测试可在没有权重时完成。

**真机推理另需准备以下资源。** 先核对[文件和目录清单](../v2/Qwen4Local-RC2/assets.json)及[引擎版本和安装步骤](../v2/Qwen4Local-RC2/NOTICE.md)。仓库不含模型、第三方引擎、转换好的专家包或角色素材。

| 用途 | 需要核对的内容 |
| --- | --- |
| ①③⑥ | Strata 0.1.77 Windows CUDA 13、完整 `terminal/current`、GSQ-RCO IQ3_XXS 模型与 pack、相应分词器、专家及投影器等配套文件 |
| ②④ | SM 120、Basalt 0.8.0、独立的 Python 环境、NVFP4 模型。**仍需要 Strata 的分词环境和①的 IQ3 分词器** |
| ⑤ | Strata、UD-IQ4_XS 对应的模型、pack 和分词器，长文配图还需视觉投影器 |

- **②④卡在分词时**，先检查 `terminal/current` 下的 Python、`serve/server.py` 和 `tools/strata_tokenizer.py`。数据目录下 `strata/packs/qwen4-35b-a3b-gsq-rco-iq3_xxs/tokenizer` 应包含 `vocab.json`、`merges.txt`、`token_type.json`、`tokenizer.json`、`chat_template.jinja`。见[请求准备](../v2/Qwen4Local-RC2/src/local_session.py)与[分词代码](../v2/Qwen4Local-RC2/src/token_count.py)。
- 按安装说明执行 `configure.py`。它会检查输入路径与切换器并生成 `runtime/bundle`，没有逐个验证外部模型和引擎。已有环境变量 `QW4_BASE` 会优先使用。先检查它是否指向旧版。不要把别的权重改名顶替，也不要跳过版本检查。
- 以下用本机通用入口 **18081**。旧切换器、桌宠独立后端和其他推理服务不要同时占用测试资源。只管理你自己启动的服务。

## 3　先用两道短题，确认模式和图片都对

安装并配置完成后运行。这里用① 128K 举例。若 `start` 失败或端口占用，先停在这一步检查，勿操作已有服务。

```powershell
.\Qwen4.ps1 start
.\Qwen4.ps1 status
.\Qwen4.ps1 plan '你好' --mode 1 --context-window 131072
```

确认空载并查看 `mode、key、capacity、pool_workers、vram_reserve_mib`。如果最后一项为 896，执行下方示例。如果为 1792，把命令中的 `896` 换成 `1792` 并单列结果。`--reserve` 只核对实际选择，不能切换档位。看到预留不符、在忙、资源不足时先看计划和空闲资源，别为拿到一个数字绕过保护。

```powershell
.\.venv\Scripts\python.exe -I -B ..\reproduce\replay.py --case smoke --mode 1 --window 128 --reserve 896 --run
.\Qwen4.ps1 stop
```

检查 `text` 和 `picture` 两行都为 `"exact": true`，目标分别是 `85176` 和 `X8-35`。进程正常退出也要看答案。首 token 看 `first_s`，正文首字看 `visible_s`，用户实际等待看 `client_s`。基准机为 RTX 5060 Laptop 8 GB、32 GB RAM，其他配置先比正确性，再比等待时间。

### 按用途换题

下面的选项放在 `replay.py` 和 `--run` 之间。每组先启动对应服务，结束后停止它。若沿用相同服务，先用 `.\Qwen4.ps1 unload` 并确认 `status` 为空载。改变启动参数要先停止再重开。默认用 `.\Qwen4.ps1 start`，小千和④专机另有说明。

| 模式 | 复现参数 | 判读方法 |
| --- | --- | --- |
| ① 标准 | `--case mixed --mode 1 --reserve 896` | 只适用于实际选中 896 的分支。检查图文答案及七项合计。1792 分支可改用 `--case prose --mode 1 --reserve 1792`，题型不同，另列结果 |
| ② 标准 | `--case hard30 --mode 2 --reserve 1664` | 逐题等权均速。30 题耗时较长，无自动评分，不运行模型写出的代码 |
| ③ 极限 | `--case lookup --mode 3 --reserve 320` | 检查 `key` 同长、答对和首 token。若计划为 448 需按实际值填写。匹配优化条件的机器无法用命令强制调回 448 开发对照 |
| ④ 极限 | `--case lookup --mode 4 --reserve 1152` | 先跑默认设置。复测上期题目可另跑 `--case M03 --mode 4 --reserve 1152`，核对 `exact_final_line`，单题单列 |
| ⑤ 人类与长文 | `--case study --mode 5` | 512K 真长文再补图。`correct` 应为真，答案为 `120\|X8-35`，`cached` 大于 499,000。整段看 `staged_total_s`，原机 515.532 秒 |
| ⑥ 小千 | `--case wake --mode 6` | 先用 `.\Qwen4.ps1 start --companion`。4K 两次相同文字，分看首次与热机 `client_s` 和 `exact`。不读屏、不验证对话记忆 |

①至⑤可以用 `--case short --mode 4 --window 128` 和 `--case short --mode 4 --window 512` 比较同一短文，替换模式号即可。`smoke` 也支持两个窗口。`hard30` 只有⑤可以指定 512K。**打开 512K 窗口与实际送入约 50 万 token 要分开记。** [两批数据对照表](../v2/reproduce/windows.md)的第一批是调优期直测，第二批是定稿入口验收。不要把两个批次或引擎计时、入口计时混在一起。

## 4　④专机实测，看看调完后自己少等了多久

只在本机资源充足且准备好②④的依赖时做。选择 320 分支要求 **SM 120、报告总显存恰为 8,151 MiB**、空载 RAM 至少 22.6 GiB、可用显存至少 7,550 MiB。只适用明选④ 128K 纯文字，输入与回答预算合计不超过 102,400 token。还要通过非全屏、Windows 剩余可提交量至少 25 GiB 及连续三次 GPU 利用率低于 6%、CPU 低于 55%、GPU 温度低于 60°C 等检查。原机最低可用显存曾仅余 332 MiB。[分支条件](../v2/Qwen4Local-RC2/src/policy.py)不满足时保留默认配置，其他显卡可做第 3 步的同机对照。

**A 组**先用默认④。确认前一组已停止。以下把每次测试保存在新目录，留在本机。`start` 或重播一旦报错就不要继续比较。每次 `stop` 只用于本次成功启动的服务。

```powershell
$run = New-Item -ItemType Directory -Path (Join-Path $env:TEMP ("rc2-" + [guid]::NewGuid()))
$A = Join-Path $run.FullName "A.txt"
$B = Join-Path $run.FullName "B.txt"
.\Qwen4.ps1 start
if ($LASTEXITCODE -ne 0) { throw "Start A failed" }
try {
    .\.venv\Scripts\python.exe -I -B ..\reproduce\replay.py --case lookup --mode 4 --reserve 1152 --run > $A
    if ($LASTEXITCODE -ne 0) { throw "Run A failed" }
} finally {
    .\Qwen4.ps1 stop
}
```

**B 组**等显卡恢复空闲，再开纯文字专机。两组使用同一台机器、模型、引擎、题目、窗口、供电及散热条件。不要加 `--portable-fast`。

```powershell
.\Qwen4.ps1 start --dedicated-text
if ($LASTEXITCODE -ne 0) { throw "Start B failed" }
try {
    .\.venv\Scripts\python.exe -I -B ..\reproduce\replay.py --case lookup --mode 4 --reserve 320 --run > $B
    if ($LASTEXITCODE -ne 0) { throw "Run B failed" }
} finally {
    .\Qwen4.ps1 stop
}
$run.FullName
py -3.11 -I -B $check --compare $A $B
```

示例按原顺序核对预热和五项请求，剔除 `warm` 后汇总五项 `generation_s`，单列 `key` 的 `first_s`。`saved` 为正表示省时，负值表示更慢。两份记录都要在 128K、11 个工作线程下运行，`key` 输入 102,030 token，`key` 和 `math` 的 `exact` 都应为真，三项长生成各输出 512 token。输出量、缓存、模型复用或结束原因不同等情况会拒绝配对。可单看原始记录，不要删掉失败或较慢的轮次。

**这个百分比只描述你的两次入口计时。** 脚本看不到机器型号、模型文件哈希和后台进程，也不判断自由生成的质量。影片的 18.19% 来自同版引擎直测。入口多了请求处理，数值可能更高或更低。

## 5　怎样判断自己的优化值得保留

- **先看结果。** 长文查找和图片都要答对。短输出、截断、降量化或换题后得到的高 tok/s 另列，不能当作同质量提升。`wall_tps` 是输出 token 数除以 `generation_s − first_s`，和引擎日志里的 `engine_decode_tps` 分开。
- **一次只改一个因素。** 常用短对话先测 128K，再在实际长文需求下测 512K。日常模式连同浏览器响应一起观察。推理专机看整组耗时、首字和稳定性。小千分开记冷唤醒、热机追问及在忙次数。先不改模型精度。
- **有差异再复跑。** 先做一对筛选。差异小或准备公开结论时，可重复三对以上，交替先后顺序，保留原始结果和失败次数，报告中位数与范围。每次用新的日志名。第一次启动、预热和正式题不要合计为同一个数字。
- **欢迎提交配置。** 可在 [Issues](https://github.com/913688905/Qwen4-8G-32G-Six-Modes/issues) 贴下表。只发必要统计，去掉私人路径、密钥、聊天和屏幕内容。不要上传 `runtime`、完整环境变量或权重。

| 记录项 | 你的结果 |
| --- | --- |
| GPU、显存、CPU、RAM、驱动、供电 | |
| 引擎与模型版本、量化、模式、窗口、预留、线程 | |
| 题组、输入与输出 token、缓存、轮数、失败次数 | |
| 答案检查、首 token、正文首字、整组秒数、客户端耗时 | |
| 峰值温度、最低可用显存和内存、唯一调整项 | |
