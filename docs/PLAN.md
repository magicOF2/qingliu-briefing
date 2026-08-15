# 「清流简报」—— 可自部署的 AI 资讯简报系统（MVP 开发计划 v1.2）

## 1. 项目概要

**定位**：个人自部署的 AI 资讯简报工具。多源采集 → 规则过滤 + 去重 → LLM 打分（相关性 + 显著性）→ 每日简报 → 推送到手机（ntfy / 飞书）。面向两类用户：小白（下载 Windows 单 exe，双击即用）与技术用户（Docker Compose 自部署）。中文界面优先，开源发布，作为作品集项目。

**已锁定的决策**：
- 后端 Python + FastAPI；MVP 形态为 **PyInstaller 单 exe（Windows 优先，Mac 后续）+ 自动打开浏览器**；同时保留 Docker Compose 形态。
- 前端 **Vue 3 + Vite + PWA**；数据库 **SQLite**；调度用 **APScheduler**（进程内置）。
- LLM 统一走 **OpenAI 兼容 API 抽象**，不用本地 Ollama；默认预设 DeepSeek（国内直连），同时支持 Kimi / 通义 / Gemini / OpenRouter / 自定义 base_url。
- 手机端：**ntfy 推送 + PWA 阅读**；**飞书 = 自建应用单聊推送**（app_id + app_secret → tenant_access_token → open_id → im/v1/messages）。
- 访问安全：**默认仅绑定 127.0.0.1；设置中可开启局域网模式并生成访问令牌**，手机在同一 WiFi 或 Tailscale 下阅读。
- 产品工作名「清流简报」（仓库暂用 `qingliu`，正式发布前可改名）。

**开发环境约定**：
- **项目根目录（已确认存在且为空）**：`C:\mylaptopdata\mydatabase\50-Projects-Windows\_03_codeAndWorkspace\_031_workspace\qingliu`，git 仓库与全部源码都在此目录下创建。
- **主开发环境 = Windows 原生（PowerShell）**：本机已具备 Python 3.12.7 / Node 24 / Git 2.53；PyInstaller 无法交叉编译，Windows exe 必须在 Windows 上构建，开发与打包环境保持一致。
- **WSL2 = 辅助环境**：仅用于 Docker/Linux 侧验证（Docker 本机未装，后续可装 Docker Desktop 以 WSL2 为后端，或直接在 WSL 内装 Docker Engine）。
- `.venv` 与 `node_modules` 不跨环境共享，WSL 内使用须重建；两端用 git 同步；仓库含 `.gitattributes` 统一行尾。

## 2. 技术栈与架构

**依赖选型**：
- 后端：`fastapi` + `uvicorn` + `apscheduler` + `feedparser` + `httpx` + `pydantic`；数据层用**标准库 sqlite3 + 薄 DAO 层**（不引 ORM，减小打包体积）；打包 `pyinstaller`（one-dir，`--noconsole`，日志写 `./data/logs`）。
- 前端：`vue3` + `vue-router` + `pinia` + `tailwindcss` + `vite-plugin-pwa`；构建产物由后端静态挂载。
- 部署：`Dockerfile` + `docker-compose.yml`（后端容器 + 可选 RSSHub 服务）；镜像构建与验证在 GitHub Actions 完成，本地可后续在 WSL2 验证。

**目录结构（monorepo，均位于项目根目录下）**：
```
qingliu/
  backend/app/
    main.py          # FastAPI 入口：初始化 DB、加载设置、拉起调度器、自动开浏览器
    config.py        # 配置：data/settings.json + 环境变量覆盖（QINGLIU_PORT、QINGLIU_HOST）
    db.py            # SQLite（表：sources/topics/articles/digests/settings/read_state）
    scheduler.py     # APScheduler：默认每日 08:00/20:00 + 启动即跑一次 + 手动触发
    pipeline/collector.py  # RSS/Atom 采集（feedparser，按域名限速 2 req/5s，可配 RSSHub 地址）
    pipeline/dedup.py      # 三层去重：URL 规范化 → 标题归一化相似度 → 正文前 N 字指纹
    pipeline/filter.py     # 规则预筛：关键词/正则、来源权重、时间衰减（借鉴 ai-daily-news 成本控制模式）
    pipeline/scorer.py     # LLM 打分：OpenAI 兼容抽象，JSON 输出 {relevance, significance, reason}
    pipeline/digest.py     # 简报模板生成 + Markdown 导出
    topics.py              # 主题管理（名称/自然语言描述/关键词/阈值/启用）
    push/base.py           # PushChannel 抽象接口 + 注册表
    push/ntfy.py           # POST {server}/{topic}；默认 ntfy.sh，topic 随机生成
    push/feishu.py         # 飞书自建应用：token 缓存(2h) → 手机号/邮箱查 open_id → 发单聊消息
    web/                   # 挂载前端构建产物 + PWA 静态资源
  frontend/src/            # 视图：首页阅读、主题管理、源管理、设置、首次运行向导
  docker/                  # Dockerfile、compose.yml、.env.example
  docs/                    # ARCHITECTURE.md、USER_GUIDE.md、FEISHU_SETUP.md
  tests/                   # pytest 单测 + 集成测试（mock LLM/推送）
```

**数据流**：
```
定时触发 → 采集(多源/RSSHub) → 规则预筛 → 三层去重 → LLM打分(仅候选集)
        → 按主题聚合 → 生成简报(Web+Markdown) → 推送(ntfy/飞书) → 手机PWA阅读
```

## 3. 核心功能与接口

**v1 功能范围**：
- 多源 RSS/Atom 采集，内置约 25 个中英文科技/AI/财经源包，支持自定义源与 RSSHub 实例地址。
- 自定义主题（上限 10 个）：自然语言描述 + 关键词 + 显著性阈值 + 启用开关；每个主题独立打分。
- 规则预筛先行、LLM 只处理候选集（每日全管线 LLM 调用上限可配置），模型失败时降级为关键词摘要回退，保证功能在线。
- 每日简报：Web 阅读、Markdown 导出、历史记录、阅读状态（已读/稍后读）。
- 推送：ntfy（默认）与飞书自建应用单聊（v1 必做）；`PushChannel` 接口预留 Telegram/Bark/Webhook 扩展位。
- 首次运行向导：网页上引导填写 LLM key、推送凭据、主题与源，全部写入 `data/settings.json`。

**核心 API（v1）**：
- `GET /api/health`；`GET/POST/PUT/DELETE /api/topics`、`/api/sources`、`/api/settings`
- `GET /api/digests/latest`；`GET /api/articles?topic=&date=`；`POST /api/pipeline/run`（手动触发）
- `POST /api/push/test`（测试各通道）；`GET /api/onboarding/status`、`POST /api/onboarding/complete`
- 鉴权：默认本机模式不校验；开启局域网模式后所有 API 强制校验 Bearer 访问令牌（`secrets.token_urlsafe(32)` 生成，设置页可重置）。

**飞书接入细节（v1）**：用户在飞书开放平台创建企业自建应用，开启权限 `im:message:send_as_bot` 与 `contact:user.base:readonly`，发布到企业内（个人团队自己可审核）；向导提供图文步骤，配置项为 app_id / app_secret / 接收人手机号或邮箱。token 缓存 2 小时；发送失败自动重试 2 次并在 Web 端标记失败原因。

## 4. 开发阶段与验收标准

**里程碑**：
- **M1 骨架**：在项目根目录初始化 git 仓库与 monorepo、FastAPI 健康检查、SQLite schema、Vue 空壳 + PWA 基础（Windows 原生开发）。
- **M2 管线核心**：采集 → 规则预筛 → 去重 → LLM 打分 → 简报；CLI 命令 `python -m qingliu run --once` 可离线跑通（mock LLM）；单测覆盖。
- **M3 Web 与配置**：主题/源/设置 CRUD + 首次向导 + 阅读页 + Markdown 导出。
- **M4 推送与调度**：PushChannel 抽象、ntfy、飞书自建应用、APScheduler 定时任务。
- **M5 交付形态**：Windows 原生 PyInstaller 打包脚本 + 自动开浏览器 + `./data` 数据目录；Dockerfile + compose；README 与两份用户文档。
- **M6 发布准备**：GitHub Actions CI（后端单测 + 前端构建 + Windows 打包 + Docker 镜像构建）、真实设备验收、博客/视频发布素材。

**MVP 完成定义（验收）**：小白用户下载 exe → 双击 → 浏览器自动打开向导 → 填好 key/主题/源 → 次日按设定时间在 ntfy 或飞书收到简报，并在手机 PWA 上能阅读；技术用户 `docker compose up` 得到同样结果；`pytest` 全绿。

## 5. 测试计划与假设

**测试**：
- 单元：去重合并、规则预筛、LLM JSON 解析（mock 响应）、推送通道（mock HTTP）、token 鉴权、配置校验。
- 集成：临时 SQLite + 本地样例 feed 文件跑完整管线，不依赖外网与真实 API。
- 手工验收：向导全流程、局域网模式 + token、PWA 添加到主屏、ntfy 与飞书真实推送各一次、exe 在干净 Windows 环境双击运行。
- CI：GitHub Actions 跑 pytest + 前端 build + Windows 打包 + Docker 镜像构建；本机无 Docker，Linux/Docker 侧验证用 WSL2 或 CI 完成。

**明确假设与默认值**：
- 默认端口 8765（冲突自动递增）；调度默认 08:00 / 20:00；主题上限 10；LLM 默认 DeepSeek；ntfy 默认公共服务器（可在设置里改自建地址）。
- 数据目录：exe 旁 `./data`（便携、可备份）；Docker 版用 volume 挂载。
- 手机 PWA 依赖同一 WiFi 或 Tailscale 的局域网模式，v1 不做公网穿透内置。
- 不照搬任何开源项目代码，仅借鉴架构模式：ai-daily-news（规则打分前置）、tony-stark-eth/news-aggregator（模型回退、按域名限速、推送抽象）、Cruxwire（可解释打分与阅读体验）、RSSbrew（过滤规则分组设计，AGPL 只参考不搬码），README 中致谢。
- 实施阶段把本计划落为项目根目录下的 `docs/PLAN.md`，按 M1→M6 顺序开发；Mac 打包与英文界面列入 v2。
