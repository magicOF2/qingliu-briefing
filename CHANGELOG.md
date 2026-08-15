# Changelog

本项目遵循 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/) 与 [语义化版本](https://semver.org/lang/zh-CN/)。

## [Unreleased]

### Added
- 展示模式二选一：**话题模式**（每主题默认 10 个话题，每个话题由 AI 生成中文标题 + 100-200 字详细中文概括）与**文章模式**（传统列表，每主题 20 篇，其中 3 篇 AI 重点解读），设置页可视化切换。
- 站内阅读器与全文抓取（trafilatura），文章标题直达站内阅读，自动标记已读。
- SMTP 邮件推送通道（`PushChannel` 扩展），设置页可视化配置与测试。
- 管线运行看板：`pipeline_runs` 记录 + `/api/stats` + 前端状态页（运行历史、LLM 用量、源健康）。
- 前端单元测试（Vitest）与 ESLint 代码检查，CI 已接入。
- Linux/Docker 下敏感配置加密（Fernet + `QINGLIU_SECRET_KEY` 环境变量）。

### Fixed
- 修复采集过程中源被自动停用导致当轮候选为 0 的竞态（prefilter 不再依赖 `sources.enabled`）。
- 修复 LLM 话题概括解析失败（单对象 JSON 用 `parse_llm_json` 误解析为空）。
- 修复 ntfy 推送中文标题的 ascii 编码错误（自定义头 URL 编码）。

### Changed
- 版本号升至 0.3.0；新增 MIT LICENSE 与中英双语 README。
- 依赖锁定：新增 `requirements.lock`、`requirements-dev.txt` 拆分与前端 `package-lock.json`。
- 开源化：CONTRIBUTING、CODE_OF_CONDUCT、pre-commit、ruff 全绿、CI 增加 Docker Hub 多架构推送与 GitHub Release 自动发布。

## [0.2.0] - 2026-08

### Added
- 首次运行向导、主题/源/设置可视化配置。
- 规则预筛 + LLM 打分 + 三层去重 + 每日简报 + ntfy/飞书推送。
- Web 阅读、Markdown 导出、简报历史与版本切换、同话题聚合与 AI 话题总结（中英）。
- 稍后读、收藏、不感兴趣反馈。
- PWA、局域网 Bearer 访问令牌。
- CI（后端测试 / 前端构建 / Windows 打包 / Docker 构建）。
