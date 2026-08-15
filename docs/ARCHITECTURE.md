# 架构说明

## 目录结构

```
qingliu/
  backend/app/
    main.py          # FastAPI 入口、API、鉴权、静态前端挂载
    config.py        # data/settings.json + 环境变量覆盖
    db.py            # SQLite schema 与薄 DAO
    scheduler.py     # APScheduler 定时任务
    runner.py        # 管线编排
    topics.py        # 主题管理
    pipeline/
      collector.py   # RSS/Atom 采集 + 域名限速
      filter.py      # 来源归属 + 关键词预筛
      dedup.py       # 三层去重
      scorer.py      # 按主题 LLM 打分与关键词回退
      source_suggest.py  # 内置目录 + LLM 源推荐与 feed 验证
      digest.py      # 简报生成
    push/
      base.py        # PushChannel 抽象 + 注册表
      ntfy.py        # ntfy 通道
      feishu.py      # 飞书自建应用通道
  frontend/          # Vue 3 + Vite + PWA
  tests/             # pytest 单元/集成测试
  docker/            # Dockerfile + Compose
  scripts/           # PyInstaller spec + build.ps1
```

## 数据流

```mermaid
flowchart LR
  T[定时/手动触发] --> C[按主题源并集采集]
  C --> F[来源归属 + 关键词预筛]
  F --> D[三层去重]
  D --> S[按主题独立打分]
  S --> A[LLM 打分/话题聚类/摘要]
  A --> G[按主题生成简报]
  G --> P[ntfy/飞书推送]
  G --> W[Web/PWA 阅读]
```

## 数据库

SQLite 表：

- `sources`：RSS 源
- `topics`：主题
- `topic_sources`：主题与源的多对多关联，带主题级权重和启用状态
- `articles`：文章；同一篇文章匹配多个主题时会保留多行，每行对应一个 `topic_id`；`takeaway` 保存一句话摘要
- `digests`：简报快照，`article_ids` 保存 JSON 数组；`overview` 保存主题「今日速览」；`story_clusters` / `story_clusters_en` 保存中英双语话题卡
- `read_state`：阅读状态（`unread` / `read` / `later`）
- `favorites`：主题与文章收藏（`item_type` + `item_id`）
- `settings`：保留的键值设置表（当前主配置在 `data/settings.json`）

## 去重

1. URL 规范化：去掉 `utm_*`、`spm`、`ref` 等跟踪参数，小写 scheme/host，去除 `www.`
2. 标题归一化：NFKC + 小写 + 去符号，使用 `SequenceMatcher`，阈值 `0.92`
3. 正文前 120 字指纹：SHA-256

已有历史文章会预先载入哈希集合，避免跨批次重复入库。

## LLM 打分

- OpenAI 兼容 `/chat/completions`
- 评分单位为「文章 × 主题」：每个主题按 5 篇一批独立调用，提示词包含主题名、描述、关键词与来源名
- 每批返回带 `index` 的 JSON 数组，包含该主题下的 `relevance` / `significance` / `reason` / `takeaway`
- 可配置「评分时包含正文」与「按主题上下文评分」；无 LLM 时回退打分也按主题关键词命中和主题级权重区分
- 第二阶段按主题生成 `overview`，避免只做“是否值得读”的单一判断
- 第三阶段对每个主题 Top-N 文章生成深度要点（`deep_summaries`，默认 3 篇）
- 话题卡：同一新闻事件的报道先聚类，再由 LLM 按界面语言生成简洁话题标题与 100-200 字/词综合总结，同时保存中英两版
- 使用 `response_format: json_object`，解析器兼容 Markdown 代码块和裸 JSON
- `data/llm_usage.json` 记录每日调用次数，超过 `daily_call_limit` 或请求失败时使用关键词规则回退

## 安全

- 默认仅绑定 `127.0.0.1`
- 开启局域网模式后绑定 `0.0.0.0`，所有 `/api`（除 `health`、`onboarding/status`）要求 `Authorization: Bearer <token>`
- 令牌默认 `secrets.token_urlsafe(32)` 生成，设置页可重置

## 打包

PyInstaller one-dir：`QingliuBrief.exe` 旁生成 `_internal/`，前端静态资源打包进 `_internal/frontend/dist`；`data/` 始终放在 exe 旁，便于备份和迁移。
