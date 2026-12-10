---
name: codex-setup
description: >-
  Install and configure Codex CLI against the AMD LLM Gateway on Windows 11
  (npm install, PowerShell profile, config.toml, model switch, common errors).
  Use when setting up Codex, connecting Codex to AMD LLM Gateway, writing
  ~/.codex/config.toml, or debugging Codex login/timeout/API key issues.
version: 1.0.0
scope: Windows 11 Codex CLI + AMD LLM Gateway
last_updated: 2026-10-10
---

# Codex CLI + AMD LLM Gateway 配置指南

## 前置条件

- Windows 11，已安装 Node.js 和 npm
- 持有 AMD 内部 LLM Gateway 的 `LLM_GATEWAY_KEY`

---

## 步骤一：安装 Codex CLI

在 PowerShell 中运行：

```powershell
npm install -g @openai/codex
```

验证安装：

```powershell
codex --version
```

---

## 步骤二：配置 PowerShell Profile

```powershell
notepad $PROFILE
```

写入以下内容（替换为你的真实 key）：

```powershell
# AMD LLM Gateway
$env:LLM_GATEWAY_KEY = "your_key_here"
$env:OPENAI_API_KEY = $env:LLM_GATEWAY_KEY
```

保存后，重开 PowerShell 窗口生效，或执行：

```powershell
. $PROFILE
```

---

## 步骤三：配置 Codex

打开配置文件：

```powershell
notepad $env:USERPROFILE\.codex\config.toml
```

在文件顶部加入以下内容（替换 key）：

```toml
model = "gpt-6-astra"
model_provider = "amd_gateway"
model_reasoning_effort = "low"

[model_providers.amd_gateway]
name = "AMD LLM Gateway"
base_url = "https://llm-api.amd.com/openai/gpt-6-astra"
wire_api = "responses"
query_params = { api-version = "2025-04-01-preview" }
http_headers = { "Ocp-Apim-Subscription-Key" = "your_key_here" }
```

同时确保以下这行被注释掉（禁止强制 ChatGPT 登录）：

```toml
# forced_login_method = "chatgpt"
```

---

## 步骤四：运行

```powershell
codex
```

---

## 切换模型

修改 `config.toml` 中的 `model` 和 `base_url` 两处：

| 模型            | base_url                                     |
| --------------- | -------------------------------------------- |
| `gpt-6-astra`   | `https://llm-api.amd.com/openai/gpt-6-astra` |
| `gpt-5.2-codex` | `https://llm-api.amd.com/openai/gpt-5-codex` |
| `gpt-5.3-codex` | `https://llm-api.amd.com/openai/gpt-5-codex` |
| `gpt-5.6-sol`   | `https://llm-api.amd.com/openai/gpt-5-codex` |

也可以在启动时通过参数指定：

```powershell
codex -m gpt-5.2-codex
```

---

## 常见问题

**Q: 提示 `API key login is disabled by this workspace`**

`config.toml` 里有 `forced_login_method = "chatgpt"`，注释掉即可。

**Q: 连接超时 `request timed out`**

检查 `[model_providers.amd_gateway]` 中的 `base_url` 是否正确，以及 `Ocp-Apim-Subscription-Key` 是否填写了真实 key。

**Q: PowerShell 执行 profile 报错**

先执行以下命令允许运行脚本：

```powershell
Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned -Force
```
