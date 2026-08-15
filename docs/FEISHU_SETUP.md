# 飞书推送配置

## 1. 创建企业自建应用

1. 打开 [飞书开放平台](https://open.feishu.cn/app) 并登录。
2. 创建「企业自建应用」。
3. 进入“凭证与基础信息”，复制 `App ID` 和 `App Secret`。

## 2. 开通权限

在“权限管理”中开通：

- `im:message:send_as_bot`：以应用身份发送单聊消息
- `contact:user.id:readonly`：通过手机号或邮箱查询用户 user_id（发送单聊必需）
  - 注意：这是 `batch_get_id` 接口实际要求的权限。若在权限管理搜索不到，
    可用以下链接直达申请（替换成你的 app_id）：
    `https://open.feishu.cn/app/<你的app_id>/auth?q=contact:user.id:readonly`

## 3. 发布版本

1. 在“版本管理与发布”创建版本。
2. 添加可用范围：至少包含你自己。
3. 提交审核。个人团队通常可自己审核通过。

## 4. 填入清流简报

在“设置 → 推送”中填写：

- 飞书 App ID
- 飞书 App Secret
- 接收人类型：手机号或邮箱
- 接收人：你的手机号或邮箱

保存后点击“测试飞书”。

## 5. 故障排查

| 错误 | 原因与处理 |
| --- | --- |
| 获取飞书 token 失败 | App ID / Secret 错误，或应用未启用 |
| `batch_get_id` 返回 400，code 99991672（Access denied） | **未开通 `contact:user.id:readonly` 权限**。用错误信息中的链接一键申请，或到权限管理搜索该权限开通，然后重新发布版本 |
| 未找到匹配的飞书用户 | 手机号/邮箱不在应用可用范围内 |
| 无发送权限 | 未开通 `im:message:send_as_bot` 或未发布版本 |

## 安全提示

- `App Secret` 只保存在本地 `data/settings.json`，不会上传。
- 不要在公开仓库提交 `data/`。
- 若 Secret 泄漏，请在飞书开放平台重置。
