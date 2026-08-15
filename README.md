<div align="center">

# 清流简报 · Qingliu Briefing

**自部署的 AI 资讯简报系统** · Self-hosted AI news briefing

多源 RSS 采集 → 规则过滤 + 三层去重 → LLM 打分 → 话题聚合 → 多端推送
RSS collection → rule filter + 3-layer dedup → LLM scoring → story grouping → multi-channel push

[![CI](https://img.shields.io/github/actions/workflow/status/magicOF2/qingliu-briefing/ci.yml?branch=main&label=CI&logo=github)](https://github.com/magicOF2/qingliu-briefing/actions)
[![License](https://img.shields.io/github/license/magicOF2/qingliu-briefing?color=blue)](LICENSE)
[![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Vue](https://img.shields.io/badge/Vue-3-42b883?logo=vuedotjs&logoColor=white)](https://vuejs.org/)
[![Docker](https://img.shields.io/badge/Docker-ready-2496ED?logo=docker&logoColor=white)](docker/compose.yml)
[![PRs Welcome](https://img.shields.io/badge/PRs-welcome-brightgreen.svg)](CONTRIBUTING.md)

[English](README.en.md) · [中文](README.md)

</div>

---

## ✨ 特性

- 📡 **内置 47 个中英文科技 / AI / 财经 / 开发者 / 产品 RSS 源**，支持自定义源与 RSSHub
- 🧩 **双展示模式**：话题模式（每主题生成 N 个话题，每个话题有 AI 中文标题 + 100-200 字详细中文概括）与文章模式（传统列表 + Top-N AI 重点解读）
- 🎯 **多主题并行**：每个主题独立配置信息源、关键词、正则、显著性阈值与主题级权重（上限 10 个主题）
- 🔍 **三层去重**：URL / 标题 / 正文指纹，同话题跨源聚合，避免重复内容
- 🤖 **LLM 两阶段处理**：按主题独立打分（相关性 + 显著性）→ 生成一句话摘要、今日速览与话题概括；LLM 失败自动降级为关键词规则，保证简报可生成
- 🌐 **中英双语**：界面中英切换；话题总结中英双语生成
- 📱 **PWA 阅读**：可安装到手机，支持字号、浅色/深色主题
- 🔔 **多通道推送**：ntfy、飞书（自建应用），`PushChannel` 接口可扩展
- 📚 **完整阅读闭环**：简报历史与版本切换、Markdown 导出、稍后读、收藏、不感兴趣反馈（自动降权）
- 🚀 **开箱即用**：首次运行向导、Docker 一键部署、Windows 单文件打包、局域网 Bearer 令牌

## 🖼️ 截图

> TODO: 添加截图（首页、简报阅读、话题模式、设置页）

## 🚀 快速开始

### 方式一：Docker（推荐）

```bash
cd docker
cp .env.example .env
docker compose up -d
# 打开 http://localhost:8765
```

可选启动 RSSHub（需要更多源时）：

```bash
docker compose --profile rsshub up -d
```

### 方式二：源码运行（开发）

```bash
# 后端
python -m venv .venv
.venv/Scripts/python.exe -m pip install -r backend/requirements.txt   # Windows
# .venv/bin/python -m pip install -r backend/requirements.txt         # Linux/macOS

# 前端
cd frontend
npm install
npm run build
cd ..

# 启动（默认 http://127.0.0.1:8765）
.venv/Scripts/python.exe -m qingliu run
```

首次启动自动打开浏览器进入首次运行向导（配置 LLM 与推送；不填 API Key 也能用关键词规则回退生成简报）。

### 只跑一次管线（不启动 Web）

```bash
.venv/Scripts/python.exe -m qingliu run --once
```

## ⚙️ 配置

所有配置保存在 `data/settings.json`（通过设置页可视化修改）。

| 项 | 默认值 | 说明 |
|---|---|---|
| 端口 | `8765` | 冲突时自动递增 |
| 调度时间 | `08:00` / `20:00` | 启动即跑一次（`run_on_startup`） |
| LLM | DeepSeek `deepseek-chat` | 任意 OpenAI 兼容接口 |
| 展示模式 | 话题模式 | 每主题 10 个话题 / 文章模式 20 篇 + 3 篇重点解读 |
| 数据目录 | `./data` | SQLite + 配置 + 日志 |
| 密钥加密 | Windows DPAPI / Fernet | Linux/Docker 请设置 `QINGLIU_SECRET_KEY` |

## 🧪 测试

```bash
.venv/Scripts/python.exe -m pytest -q
```

## 🐳 Docker

```bash
docker build -f docker/Dockerfile -t qingliu .
```

镜像已发布到 Docker Hub（见 [Releases](https://github.com/magicOF2/qingliu-briefing/releases)）。

## 📄 文档

- [用户指南](docs/USER_GUIDE.md)
- [架构说明](docs/ARCHITECTURE.md)
- [飞书推送配置](docs/FEISHU_SETUP.md)
- [成熟度评审](docs/EVALUATION.md)
- [优化路线图](docs/OPTIMIZATION_ROADMAP.md)
- [开源化计划](docs/OPENSOURCE_PLAN.md)

## 🤝 贡献

欢迎提交 Issue 与 PR！请先阅读 [CONTRIBUTING.md](CONTRIBUTING.md)。

## 📜 License

[MIT](LICENSE) © [magicOF2](https://github.com/magicOF2)

> 免责声明：内置 RSS 源仅作示例，请遵守目标网站的服务条款与版权规定；本项目生成内容由 LLM 产出，请以原文为准。
