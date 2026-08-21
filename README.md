# 📚 清除生词 — Custom Vocabulary Book

[![Category: Education & Learning](https://img.shields.io/badge/Category-Education%20%26%20Learning-32CD32)](https://github.com/czcode0501)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-blue.svg)](https://python.org)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

> **分类：📚 教育 & 学习工具** — 本项目属于 `教育 / 学习工具` 类别。

一款基于**记忆曲线（间隔重复）**的桌面背单词软件，为思培（CELPIP）等英语考试备考而生，也适用于任何英语词汇学习。用 Python + tkinter 编写，单文件、本地数据、开箱即用。

A spaced-repetition vocabulary trainer for CELPIP (and general English learning), built with Python + tkinter. Single file, local data, zero setup beyond `pip install`.

## 📂 Project Classification

| Category | Description |
|----------|-------------|
| 📚 **Education & Learning** | Spaced-repetition vocabulary trainer for English exam preparation (CELPIP, etc.) |

## 功能特性

- **记忆曲线复习**：答对间隔逐级拉长（1→2→4→7→15→30→60 天），答错清零并在当轮反复出现，直到答对为止
- **中文答题判定**：显示英文单词，输入中文意思；命中关键词自动判对，未命中时显示完整讲解由你自行判定
- **易混词提醒**：如果你答的中文是词库里另一个词的意思（如把 contribute 答成"分配"），软件会直接指出你弄混了哪两个词
- **便利贴讲解卡**：每题判定后显示词根拆解、画面联想、易混对比、带中文翻译的例句
- **每轮数量自定义**：设置每轮测验考多少个词，考完一轮接着下一轮；答错的词必考不占名额
- **自由练习**：当日任务完成后可加练最生疏的词，不打乱复习计划
- **真人发音**：点击小喇叭用系统语音朗读单词（Windows 自带，离线可用）
- **AI 自动生成词条**：输入英文单词，自动生成中文释义、记忆技巧、场景例句（需安装并登录 [Claude Code](https://claude.com/claude-code) 命令行，可选）
- **文档导入**：把 txt / Word / PDF 单词材料拖进软件，自动扫描提取单词入库（同样依赖 Claude 命令行）
- **自定义壁纸**：内置图片选择器换背景，整套界面配色（文字、按钮、便利贴）自动跟随壁纸色调，浅色图配深色字、深色图配浅色字
- **数据本地化**：所有单词和进度存在软件目录的 `words.json`，备份即复制

## 运行环境

- Windows 10/11
- Python 3.10+（[python.org](https://www.python.org/downloads/) 下载，安装时勾选 "Add to PATH"）

## 安装与运行

```bash
pip install -r requirements.txt
```

然后双击 `main.pyw`，或双击 `start.bat`。

首次打开自带 12 个 CELPIP 高频示例词，可直接开始测验体验完整流程。

## 添加单词

三种方式：

1. **AI 自动生成（推荐）**：点「添加单词 / 导入文档」，输入英文单词（一行一个），释义、记忆技巧、例句自动生成。需要先安装 Claude Code 命令行并登录一次：`npm install -g @anthropic-ai/claude-code`，运行 `claude` 后按提示登录
2. **文档导入**：把单词材料（txt / docx / pdf）拖进同一页面的虚线框
3. **手动填写 / 粘贴 JSON**：同页面的「手动填写」和「粘贴数据导入」按钮

导入数据格式：

```json
[
  {
    "word": "英文单词",
    "meaning": "中文释义；多义用分号",
    "keywords": ["判定关键词1", "关键词2"],
    "tip": "词根：...\n画面：...\n对比：...\n一句话：...",
    "examples": [{"en": "英文例句", "zh": "中文翻译"}]
  }
]
```

## 数据与隐私

- 单词库：`words.json`（同目录）
- 设置：`settings.json`（每轮数量、壁纸路径）
- 诊断日志：`debug.log`
- 全部数据只存在本地，软件本身不联网（AI 生成功能通过本机的 Claude 命令行进行）

## License

MIT
