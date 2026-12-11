# 研写 YanWrite

面向考研英语写作的**本地离线工作台**：支持手写拍照识别（保留原稿拼写与涂改定位）、小作文交际语义批改、逐句纠错、错题本归集，以及修改后复批对照。所有数据留在你自己的电脑里，准备完模型后可完全离线使用。

![首页工作台](docs/screenshots/01-home-desktop.png)

---

## 快速下载与使用（Windows 64 位）

> **不用配 Python / Node / 显卡环境，解压双击即可。**

1. 前往 [Releases 最新版页面](https://github.com/jkla0-5/YanWrite/releases/latest)，下载 `YanWrite-v1.0.0-win64-installer.zip`（约 550 MB）。
2. 右键把压缩包**完整解压**到普通文件夹（所在磁盘预留至少 **12 GB** 剩余空间）。
3. 双击 `Start-YanWrite.cmd`：
   - 首次启动会自动从国内源（魔搭 ModelScope，备用 HuggingFace）下载约 **9.1 GB** 的本地模型文件，支持断点续传。
   - 下载并校验完成后自动打开浏览器工作台；以后可完全离线运行。

### 常见问题
- **显卡不兼容或识别卡住**：改双击 `Start-CPU.cmd`（纯 CPU 模式）。
- **提示缺少系统组件（DLL）**：先双击 `app\runtime\VC_redist.x64.exe` 安装一次，再重新启动。
- **手机拍照传电脑**：手机和电脑连同一个 Wi-Fi，先启动工作台，再双击 `Pair-Phone.cmd`，用手机浏览器打开显示的配对链接。
- **换电脑迁移记录**：在工作台「我的 → 导出备份」导出 JSON 备份，在新电脑同一位置导入即可。

---

## 界面预览

| 手写照片点词定位原图 | 题意核对与原文评分依据 |
| :---: | :---: |
| ![手写照片定位](docs/screenshots/03a-ocr-photo-highlight.png) | ![评分依据](docs/screenshots/06-score-report-v1-evidence.png) |

---

## 仓库目录说明

本仓库包含研写工作台的核心开源源码与轻量化安装器脚本（不含本地模型权重及第三方二进制运行库）：

- `work/ocr46/`：手写识别、涂改定位、前端工作台界面与手机局域网桥接。
- `work/v13/` – `work/v43/`：小作文评分链路、语法检查封装与工作台拼装基线。
- `offline_entry.py` / `setup_resources.py` / `resources.json`：离线启动入口与首次模型拉取/校验脚本。
- `installer/`：轻量化安装包的构建脚本与自动化测试（`python -m unittest discover -s installer`）。
- `launchers/`：Windows 一键启动脚本模板与使用说明。
- `licenses/`：随发行包附带的开源组件许可证声明。
