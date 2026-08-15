# 清流简报开源化与竞争力分析（2026-08）

> 目标：上传 GitHub 开源、吸引使用者、积累人气、写进简历。
> 本文基于对当前代码库的完整审查（backend/frontend/docker/docs/tests/CI），给出与竞品的差距分析、开源化清单、优化方案与需要决策的选项。

---

## 一、现状盘点（已完成 ✅ / 缺失 ❌）

### 已完成（比多数个人项目强）
| 能力 | 位置 | 说明 |
|---|---|---|
| 完整 CI | `.github/workflows/ci.yml` | 后端测试 + 前端构建 + Windows 打包 + Docker 构建 |
| SSRF 防护 | `backend/app/pipeline/url_safety.py` | 自定义源抓取防内网/元数据地址 |
| 源健康自动停用 | `source_stats` 表 + `record_source_failure` | 连续失败 3 次自动停用 |
| 增量抓取 | ETag / Last-Modified / 304 | 已有 |
| DB migration 框架 | `backend/migrations/` + `schema_migrations` | 已有 |
| 敏感配置加密 | `secret_box.py`（Windows DPAPI） | **仅 Windows**，Linux/Docker 明文 |
| LLM 缓存 | `llm_cache.json` | 已有 |
| 搜索/筛选 | `/api/articles?q=&sort=&favorite=` | 已有 |
| OPML 导入导出 | `/api/opml` | 已有 |
| 双语 UI + 话题模式/文章模式 | 本轮刚完成 | 已有 |
| 测试 | 60 个 pytest | 后端为主，前端无测试 |

### 缺失（开源前必须 / 强烈建议）
| 项 | 现状 | 影响 |
|---|---|---|
| **git 首次提交** | 仓库 0 commit，全部文件 untracked | 无法开源 |
| **LICENSE** | 无（README 自述"暂未指定"） | 法律上他人不可用 |
| **依赖锁文件** | `requirements.txt` 用 `>=` 范围，无 lock | 构建不可复现 |
| **README 完善度** | 中文、无徽章、无截图、无演示 GIF、无英文版 | 海外/简历减分 |
| **Docker 密钥加密** | Linux 下 API key 明文写 settings.json | 安全隐患 |
| **前端测试 / lint** | 无 | 质量信号弱 |
| **版本化与发布** | VERSION 硬编码，无 changelog、无 release 流程 | 专业度减分 |
| **站内阅读器 / 全文抓取** | 无（跳原文站） | 核心体验缺口 |
| **语义去重 / 跨天话题** | 规则级 | 与竞品差距点 |
| **运行看板 / 管线历史** | 无 `pipeline_runs` 记录 | 运维弱 |
| **邮件推送通道** | 仅 ntfy / 飞书 | 通道单一 |

---

## 二、竞品对比分析

### 同类开源项目（自部署 RSS + AI 简报）
| 项目 | 定位 | 我们的优势 | 我们的差距 |
|---|---|---|---|
| **FreshRSS** | 自部署 RSS 阅读器 | AI 打分/话题/双语总结开箱即用 | 无站内阅读器、无 FTS、无用户体系 |
| **Miniflux** | 极简 RSS 阅读器 | 推送、话题聚合、向导 | 无 API 生态、移动端弱 |
| **ai-daily-news** | AI 每日新闻摘要 | 可视化配置、多主题、去重更完整 | 引用来源、全文抓取 |
| **rss-to-email / TLDR 类** | 邮件简报 | Web 阅读、PWA、飞书/ntfy | 无邮件通道（应补） |
| **Readwise/Feedly 类商业** | 云服务 | 自托管、隐私、成本低 | 体验打磨、移动端 |

### 结论
**核心差异化已经成立**：自部署 + 多主题 + LLM 两阶段 + 话题模式 + 中英双语 + 飞书/ntfy 推送，这套组合在开源里很少见。差距主要在**工程化外壳**（LICENSE、README、截图、release）和**少数能力**（站内阅读器、语义去重、邮件）。

---

## 三、开源化 checklist（按发布顺序）

### 阶段 0：发布前必做（1-2 天）
1. **git init + 首次提交**（当前 0 commit）
2. **选 LICENSE**（见决策 A）
3. **依赖锁文件**：`pip freeze` 生成 `requirements.lock`，或升级 pyproject.toml + uv
4. **README 重构**：徽章（CI/测试/Python/Node/License）+ 架构图 + 功能截图 3-5 张 + 快速开始（Docker 优先）+ 目录
5. **安全自检**：确认 `data/` 在 .gitignore（✅ 已有）、确认没有把真实 settings.json / API key 提交进 git
6. **版本号**：`VERSION = "0.3.0"`，加 `CHANGELOG.md`
7. **GitHub 仓库设置**：默认分支 main、添加 Topics（rss、ai、newsletter、self-hosted、llm、fastapi、vue、pwa）、启用 Discussions

### 阶段 1：专业度加分（2-3 天）
8. **CONTRIBUTING.md**（如何跑、如何提 PR、代码规范）
9. **CODE_OF_CONDUCT.md**（可选但推荐）
10. **pre-commit**（ruff + prettier + 简单检查）
11. **英文 README**（`README.en.md` 或双语切换；GitHub 会自动显示 `README.md`，可考虑英文为主 + 中文链接）
12. **Docker Hub 镜像**：CI 里 `docker push`（见决策 B）
13. **Release 流程**：GitHub Actions 打 tag 自动发布 Windows exe + Docker 镜像 + changelog

### 阶段 2：体验与能力（1-2 周）
14. **站内阅读器 + 全文抓取**（trafilatura，见决策 C）
15. **邮件推送通道**（SMTP，简单通用，见决策 C）
16. **管线运行看板**：`pipeline_runs` 表 + `/api/stats` + 前端状态页
17. **前端测试**：Vitest + 几个核心组件测试；加 ESLint
18. **安全加固**：Linux 下密钥加密（Fernet + QINGLIU_SECRET_KEY 环境变量）

### 阶段 3：差异化强化（长期）
19. **语义去重/聚类**（本地 embedding 或 LLM embedding API）
20. **跨天话题时间线**（story_events 表）
21. **关键词告警**（alerts 表 + 管线后匹配推送）
22. **开放 API / 插件**（可选，长期）

---

## 四、简历向建议

- 简历写项目时用一句话定位：**"自部署 AI 资讯简报系统，多源 RSS → 三层去重 → LLM 打分 → 话题聚合 → 多端推送，全栈 FastAPI + Vue3，含 CI/CD 与 Docker 交付。"**
- 加 Star 增长截图、GitHub 链接、贡献者人数（如果做成引导他人贡献）。
- 技术亮点提炼（都是加分项）：
  - 分层管线设计（规则预筛 → LLM 精排 → 降级策略）
  - 三层去重 + 话题聚类 + 双语总结
  - SSRF 防护 / 增量抓取 / 源健康自愈 / DB migration
  - Windows DPAPI 加密、PWA、飞书/ntfy 多通道推送
  - 完整 CI（测试/构建/打包/Docker 四段）

---

## 五、需要你决策的选项

### 决策 A：开源协议选哪个？
| 选项 | 优点 | 缺点 | 适合 |
|---|---|---|---|
| **MIT**（推荐） | 最宽松，使用者无心理负担，Star 增长最快 | 别人可直接商用、可闭源分叉 | 想积攒人气/简历导向 |
| **Apache-2.0** | 宽松 + 专利保护 + 商标条款 | 稍长，普通用户看不懂 | 公司背景/担心专利 |
| **AGPL-3.0** | 强制分叉也开源，防止被白嫖 | 商用公司不敢用，Star 增长慢 | 想保护成果不被闭源商用 |

### 决策 B：Docker 镜像要不要发 Docker Hub？
| 选项 | 优点 | 缺点 |
|---|---|---|
| **发 Docker Hub**（推荐） | 一键 `docker run`，使用者门槛最低，Star 吸引力强 | 需维护镜像命名与构建（CI 自动化后可忽略） |
| **只给 compose 源码构建** | 零维护 | 用户要本地 build，门槛高，劝退小白 |

### 决策 C：站内阅读器 vs 邮件推送，先做哪个？
| 选项 | 优点 | 缺点 |
|---|---|---|
| **先做站内阅读器**（推荐） | 阅读闭环是高频体验，直接提升"好用"感知 | 全文抓取有反爬/版权边际成本 |
| **先做邮件推送** | 覆盖"每天看一次简报"场景，海外用户习惯邮件 | 邮件到达率/SPF 配置有坑 |
| **两个都做** | 体验最完整 | 1-2 周工作量 |

### 决策 D：README 语言策略
| 选项 | 优点 | 缺点 |
|---|---|---|
| **中文 README + 英文摘要段落**（推荐） | 中文社区友好，国际用户也能看懂定位 | 国际用户完整体验略差 |
| **英文为主 README + 中文链接** | 国际 Star 潜力最大 | 中文用户门槛略高 |
| **双语双文件** | 最完整 | 维护两份文档成本高 |

---

## 六、建议执行顺序（给一个两周冲刺方案）

| 周 | 内容 | 产出 |
|---|---|---|
| 第 1 天 | LICENSE + git init + 首次提交 + 版本号 + CHANGELOG | 仓库可公开 |
| 第 2-3 天 | README 重构（徽章/截图/快速开始）+ 依赖锁定 + 安全自检 | 页面好看 |
| 第 4-5 天 | CONTRIBUTING + pre-commit + CI 增强（lint） | 专业信号 |
| 第 6-7 天 | 站内阅读器/全文抓取（或邮件，按决策 C） | 核心体验 |
| 第 8-10 天 | 管线看板 + 前端测试 + Linux 密钥加密 | 能力+安全 |
| 第 11-14 天 | 发布 Release（Windows exe + Docker 镜像）+ 截图/演示 GIF + 首次公开宣传（V2EX/Reddit/即刻/掘金） | 冷启动 |

---

## 七、风险与注意事项

1. **不要提交真实密钥**：`data/settings.json` 已在 .gitignore，但要确认历史无泄漏（首次提交前检查）。
2. **LLM 成本**：开源后他人使用需自备 Key，README 要明确说明；考虑给内置源打标"演示用"。
3. **内容版权**：RSS 抓取聚合属于灰色地带，README 加免责声明，建议内置源仅作示例。
4. **维护承诺**：开源前想清楚是否愿意接受 issue/PR；可以写 "Maintenance: 个人项目，会持续维护" 降低预期。
5. **命名**："清流简报" 中文名好，但国际用户难读；建议 GitHub 仓库名用 `qingliu-brief` 或英文别名，README 首行给双语定位。
