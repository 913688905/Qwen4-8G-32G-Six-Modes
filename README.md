# Qwen4 本地六模式 · Strata 与 Basalt

**②④ 报 `unverified Basalt interpreter`？** 请使用 [main 兼容修正版](https://github.com/913688905/Qwen4-8G-32G-Six-Modes/archive/refs/heads/main.zip) 里的 `v2` 目录。按旧说明建好 `py080` 的用户可以[只更新四个文件并离线检查](docs/REPRODUCE-RC2.md#py080)。模型、推理参数和视频成绩保持原样。

**核对原始发布包**　[下载原始 RC2](https://github.com/913688905/Qwen4-8G-32G-Six-Modes/releases/download/v2.0.0-rc.2/Qwen4Local-20261219-rc2-repro-v6.zip) · [校验文件](https://github.com/913688905/Qwen4-8G-32G-Six-Modes/releases/download/v2.0.0-rc.2/Qwen4Local-20261219-rc2-repro-v6.zip.sha256) · [发布说明](https://github.com/913688905/Qwen4-8G-32G-Six-Modes/releases/tag/v2.0.0-rc.2) · [上期视频的旧版指南](README-v1.md)

> **[第一次下载？跟着 RC2 复现指南实测](docs/REPRODUCE-RC2.md)**
>
> 没装模型也能用[只读计算示例](docs/verify_rc2.py)和上方原始 ZIP 核对 106 个文件，重算视频中的 15.48%、18.19% 和封面那组 6.59%。装好引擎后，可按六模式逐项验收。指南还提供④的本机对照命令、日志检查和结果记录表。②④同样需要 Strata 分词环境。

这次把旧版⑤长上下文和⑥人类对话合为新版 **⑤**，腾出 **⑥** 给桌宠小千。旧版脚本继续留在原路径。新版的程序、配置和复现实验都在 [v2/](v2/README_先讀.md)，请分开安装与启动。

| 版本 | 从哪里开始 | 适用场景 |
| --- | --- | --- |
| [main 兼容修正版](v2/) | [更新说明](docs/REPRODUCE-RC2.md#py080) | 新安装及②④启动器兼容修复 |
| [v2.0.0-rc.2](https://github.com/913688905/Qwen4-8G-32G-Six-Modes/tree/v2.0.0-rc.2/v2) | [原始发布说明](https://github.com/913688905/Qwen4-8G-32G-Six-Modes/releases/tag/v2.0.0-rc.2) | 视频发布时的原始版本 |
| [v1.0.1](https://github.com/913688905/Qwen4-8G-32G-Six-Modes/tree/v1.0.1) | [旧版说明](README-v1.md) · [旧版复现](REPRODUCE.md) | 更新前最后一次提交，保留旧版编号和参数 |
| [v1.0.0](https://github.com/913688905/Qwen4-8G-32G-Six-Modes/tree/v1.0.0) | [原始说明](https://github.com/913688905/Qwen4-8G-32G-Six-Modes/blob/v1.0.0/README.md) | 最初打标签的版本 |

## 新版怎么选

| 模式 | 用途 | 量化 | 上下文 |
| --- | --- | --- | --- |
| ① Strata 标准 | 边用桌面边推理 | IQ3 | 128K / 512K |
| ② Basalt 标准 | RTX 50 系日常使用 | NVFP4 | 128K / 512K |
| ③ Strata 极限 | 推理专机 | IQ3 | 128K / 512K |
| ④ Basalt 极限 | RTX 50 系推理专机 | NVFP4 | 128K / 512K |
| ⑤ 人类模式 | 日常问答、长文和图片 | IQ4_XS | 128K / 512K |
| ⑥ 小千 | 桌宠、短聊、按需看一帧 | IQ3 | 4K 至 32K，图片至少 8K |

验证机为 Windows x64、RTX 5060 Laptop 8 GB 和 32 GB 内存。其他显卡请先确认引擎兼容性和可用资源。非 50 系可以先看 Strata。模型、第三方引擎和角色素材需另备。小千可[接入自己的桌宠](v2/Qwen4Local-RC2/docs/XIAOQIAN_BACKEND.md)，也可[使用内置窗口](v2/Qwen4Local-RC2/docs/XIAOQIAN_SHELL.md)。手动看屏幕会读取鼠标所在显示器的可见画面，请先收好敏感窗口。

## 先离线核对，再决定是否加载模型

下载上方的 **RC2 压缩包**，解压到不含空格的本机路径。在含有 `Qwen4Local-RC2` 和 `reproduce` 的目录打开 PowerShell。克隆整个仓库的用户先进入 `v2`。以下命令只需 Python 3.11，不加载模型。

```powershell
py -3.11 -I -B .\reproduce\replay.py
py -3.11 -I -B .\reproduce\replay.py --case M03 --mode 4
```

第一条核对文件和题库，第二条预览旧视频的 M03 题。要实测请按[复现步骤](v2/reproduce/README.md)安装依赖并选择对应参数。新版的模式编号以 `Qwen4.ps1` 的选择结果为准，模板里的历史名称仅供追溯。

## 怎么读视频里的数字

- 上期的 **185.9 tok/s** 是旧④的 M03 单题。新版没有保留相同条件下这道题的速度，不能直接计算跨版本涨幅。
- 本期在同版引擎、128K 纯文字条件下各跑一轮五项请求。调整显存预留后，③合计从 75.500 秒降至 63.813 秒，④从 51.547 秒降至 42.172 秒。这里统计的是请求总时间，不含启动。④默认预留 1,152 MiB，320 MiB 仅在符合条件的专机上显式启用 `--dedicated-text` 时使用。
- [五项计时和适用条件](v2/reproduce/inference.md) · [各模式数据与限制](v2/reproduce/results.md) · [128K 和 512K 两批记录](v2/reproduce/windows.md)

## 授权

旧版沿用 [MIT](LICENSE)。新版六模式框架和小千后端采用 [Apache-2.0](v2/Qwen4Local-RC2/LICENSE)。[原切换器](v2/Qwen4Local-RC2/LICENSE.switcher)和[复现题库](v2/reproduce/LICENSE.questions)保留 MIT。第三方组件和模型遵循各自条款。
