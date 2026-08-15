# 贡献指南 · Contributing

感谢你对清流简报（Qingliu Briefing）感兴趣！任何形式的贡献都欢迎：提 Issue、修 Bug、加功能、改文档、提建议。

## 开发环境

```bash
# 后端
python -m venv .venv
.venv/Scripts/python.exe -m pip install -r backend/requirements.txt -r backend/requirements-dev.txt  # Windows
# .venv/bin/python -m pip install -r backend/requirements.txt -r backend/requirements-dev.txt        # Linux/macOS

# 前端
cd frontend
npm install
cd ..
```

## 运行测试

```bash
# 后端
.venv/Scripts/python.exe -m pytest -q

# 前端（构建验证）
cd frontend && npm run build && cd ..
```

提交前请确保：
1. 后端 `pytest` 全部通过；
2. 前端 `npm run build` 成功；
3. 如果修改了后端代码，运行 `ruff check backend tests`（若已安装）。

## 代码规范

- 后端：Python 3.12，遵循 PEP 8；类型标注尽量完整；不引入不必要的新依赖。
- 前端：Vue 3 `<script setup>` 组合式 API；样式用 Tailwind。
- 提交信息用英文，遵循 [Conventional Commits](https://www.conventionalcommits.org/)：
  - `feat:` 新功能 / `fix:` 修复 / `docs:` 文档 / `test:` 测试 / `refactor:` 重构 / `chore:` 杂项
- 新增功能请附带测试；修改行为请更新 `CHANGELOG.md` 的 Unreleased 区。

## 提 PR 流程

1. Fork 仓库并创建特性分支（`feat/xxx` 或 `fix/xxx`）。
2. 提交改动（小步提交，信息清晰）。
3. 推送并创建 Pull Request，描述：
   - 动机与解决的问题；
   - 改动概要；
   - 测试情况；
   - 截图（如涉及 UI）。
4. 等待 CI 通过；维护者会尽快 review。

## Issue 模板建议

- **Bug**：描述复现步骤、期望行为、实际行为、运行环境（OS / Python 版本 / Docker 或源码方式）、相关日志。
- **Feature**：描述使用场景、期望效果、可接受的实现方式。

## 安全漏洞

发现安全漏洞请**不要**公开提交 Issue，请私信维护者（GitHub: magicOF2）或邮件联系，修复公开前我们会协调披露。

## 行为准则

请阅读 [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md)。
