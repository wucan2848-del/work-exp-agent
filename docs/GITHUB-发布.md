# 发布到 GitHub，让他人自备 API 使用

## 结论

**可以。** 本仓库从设计上就是 **BYOK（Bring Your Own Key）**：

- 大模型调用走用户自己在 `.env` 里配置的 `OPENAI_API_KEY`
- 费用完全记在**用户自己的**硅基流动 / DeepSeek / OpenAI 等平台账单上
- 你不会替别人付 token（除非你用自己的服务器 + 你的 Key 做公网演示，不推荐）

## 两种用法

| 方式 | 谁付 token | 适合 |
|------|------------|------|
| **自托管（推荐）** | 每个使用者自己的 Key | 开源仓库 + README 安装说明 |
| **你部署一台公网服务** | 默认是你付；除非做「每人填 Key」前端（当前未做） | 仅小范围演示 |

开源发布请主推 **自托管**：别人 `git clone` → 配 `.env` → 本机或自己的 VPS 跑。

## 别人怎么用（最短步骤）

```powershell
git clone https://github.com/你的用户名/work-exp-agent.git
cd work-exp-agent\backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
# 编辑 .env，填入自己的 OPENAI_API_KEY
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

浏览器打开：`http://127.0.0.1:8000/`（静态页已内嵌在后端，可不装 Node）。

### 环境变量（每人自己填）

| 变量 | 说明 |
|------|------|
| `OPENAI_API_KEY` | **必填**，用户自己的密钥 |
| `OPENAI_BASE_URL` | 兼容网关，如硅基流动、DeepSeek、OpenAI |
| `OPENAI_CHAT_MODEL` | 对话模型名 |
| `OPENAI_EMBED_MODEL` | 向量模型；可设 `none` 仅关键词检索 |
| `DATA_DIR` | 可选，数据目录 |
| `CORS_ORIGINS` | 若用独立前端域名再改 |

## 你推 GitHub 前的检查清单

1. **不要提交** `backend/.env`（已写入 `.gitignore`）
2. 只提交 `backend/.env.example`（占位符，无真实 Key）
3. 若 Key 曾经进过仓库或聊天记录 → **到平台作废并换新 Key**
4. 不要提交 `backend/data/`、`E:/work-exp-agent-data/` 等个人沉淀数据
5. 不要提交 `backend/.venv/`、`frontend/node_modules/`
6. README 里写清楚：**MIT 开源 + 使用需自备 API，费用自理**

## 公网「给别人一个网址」的说明

若希望别人**不装 Python**、只打开网页：

- 需要你把服务部署到 Render / Railway / 自己的 VPS 等
- **当前版本** API Key 在**服务端** `.env`，所有访客会共用你的 Key → **token 由你承担**
- 若要「访客各自 Key」，需要额外开发：登录 + 加密存 Key，或纯前端直连模型（有泄露风险），**现状未实现**

因此：**开源 + 自托管 = 各自 Key、各自付费**；**你一个公网 URL = 要么你请客，要么以后再做「用户填 Key」功能**。

## 许可证建议

README 已写 MIT，可保留；建议在 README 顶部加一句：

> 使用本软件调用大模型所产生的费用由配置 API 的一方自行承担。
