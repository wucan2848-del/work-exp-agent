# 工作经验积累 Agent

把每日工作（文字 / Word / PDF）自动整理成：**业务知识点**、**个人复盘**、**优化建议**，并沉淀到本地知识库，支持检索、追溯原文、纠偏学习。

> **开源使用：每人自备大模型 API Key，调用费用自理。** 在网页「模型配置」填写即可，无需改代码。

---

## 功能说明

### 你会得到什么

| 输出模块 | 内容 |
|----------|------|
| **业务知识点** | 按四层分类：业务规则层、优化方法层、效果评估层、沟通技巧层 |
| **个人复盘** | 固定 5 模块：今日精炼、当日复盘、能力短板、下一步建议、能力标签（含标准 JSON） |
| **优化建议** | 业务知识补充 + 通用能力提升，带可执行举例 |
| **知识库** | 本地 SQLite + 分层向量库，支持关键词/语义检索 |
| **原文追溯** | 每条知识点可跳转对应 `[S1][S2]…` 原文分段（含 Word 内图片） |
| **Word 导出** | 可选生成知识点 / 复盘两份 docx |

### 页面功能（Tab）

| Tab | 做什么 |
|-----|--------|
| **当日沉淀** | 填日期、上传 Word 或粘贴文字 → 一键生成并入库 |
| **完整记录** | 业务知识点库 / 个人复盘库切换；按层筛选、关键词搜索、看卡片索引；点条目看完整沉淀与原文 |
| **修改建议** | 勾选有问题的知识点 → 对照原文多轮说明怎么拆/合 → 确认后写回知识库，并积累拆解习惯 |
| **模型配置** | 填写 API Key、模型地址；测试连接；密钥存本机，不上传 GitHub |

### 适用场景

- 每日工作 / 项目复盘沉淀  
- 从 Word 会议纪要、业务文档批量萃取知识点  
- 搭建个人职业知识库，按日期、岗位、知识层检索  
- 对 AI 拆分结果不满意时，人工纠偏并让 Agent 越用越准  

---

## 使用说明

### 第一步：安装并启动

**Windows（推荐双击 `start.bat`，不受 PowerShell 策略限制）：**

```powershell
cd work-exp-agent
start.bat
```

或在资源管理器中**双击项目根目录的 `start.bat`**。

若坚持用 PowerShell 脚本：

```powershell
powershell -ExecutionPolicy Bypass -File .\start.ps1
```

**macOS / Linux：**

```bash
git clone https://github.com/你的用户名/work-exp-agent.git
cd work-exp-agent
chmod +x start.sh && ./start.sh
```

浏览器打开：**http://127.0.0.1:8000/**

### 第二步：配置 API Key（首次必做）

1. 打开顶部 **「模型配置」**
2. 填写 **API Key**（推荐 [硅基流动](https://cloud.siliconflow.cn) 注册后创建）
3. 默认已填好 API 地址与模型名，一般不用改
4. 点 **保存** → **测试连接**，看到成功即可

也可复制 `backend/.env.example` 为 `backend/.env` 填写（适合服务器部署）。**网页保存的配置优先。**

### 第三步：当日沉淀

1. 顶部填写 **公司、岗位**（可保存为默认）
2. 进入 **「当日沉淀」**
3. 选择 **工作日期**，粘贴文字或上传 `.docx` / `.pdf`
4. 点 **提交并生成**
5. 右侧查看：知识点（四层）、复盘五模块、优化建议；可点 **查看原文 [Sx]**

### 第四步：查历史

1. 进入 **「完整记录」**
2. **业务知识点库**：用筛选标签（四层）、关键词、日期范围查询
3. **个人复盘沉淀库**：按日期卡片浏览复盘摘要
4. 点击卡片 → 右侧看完整内容 + 输入原文分段
5. 若无结果，点 **同步索引** 后再查

### 第五步：改拆分（可选）

1. 在 **完整记录** 勾选一条或多条知识点
2. 点 **进入修改建议**
3. 页面上方对照 **当前知识点** 与 **对应原文**
4. 在对话框说明希望「拆成几条」或「合并成一条总括」
5. 右侧看 **方案预览** 和 **拟沉淀的拆解习惯**
6. 满意后点 **确认并写回知识库**

### 常见问题

| 问题 | 处理 |
|------|------|
| 顶部黄条「未配置 API Key」 | 去「模型配置」保存密钥 |
| 生成报错 / 502 | 检查 Key 是否有效、模型名是否正确、账户是否有余额 |
| 历史查不到 | 点「同步索引」；确认日期筛选是否过窄 |
| 知识点太简略 | 优先选带 📄 的 Word 沉淀记录，而非短文字记录 |
| 改 `.env` 不生效 | 重启后端；或改用网页「模型配置」 |

---

## 费用与隐私

- 本仓库 **不包含任何 API Key**
- 大模型调用费用在 **您自己的** 硅基流动 / DeepSeek / OpenAI 账户扣费
- 工作数据默认在本地 `backend/data/`（可通过 `DATA_DIR` 改到其他盘）
- API Key 保存在 `DATA_DIR/user_llm_settings.json`，已在 `.gitignore` 排除

---

## 环境要求

- Python 3.11+
- OpenAI 兼容 API（对话 + 可选向量模型）
- （可选）Node.js 18+ — 仅在使用 `frontend/` React 版时需要

---

## 手动启动（不用 start.ps1 时）

```powershell
cd work-exp-agent\backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

---

## 数据目录（可选 `DATA_DIR`）

```
DATA_DIR/
  app.db                    # 知识点、沉淀记录、原文分段
  user_llm_settings.json    # 网页保存的 API 配置
  media/{批次ID}/           # 图片等资源
  generated/{批次ID}/       # 可选 Word 导出
  chroma/ 或 kb_entries   # 分层向量库
```

知识按 **业务四层 + 个人复盘** 分集合存储，不按上传文件分顶层文件夹。

---

## 技术架构（开发者）

| 层级 | 技术 |
|------|------|
| UI | 内嵌静态页 `backend/app/static/index.html` |
| 后端 | FastAPI + Uvicorn |
| 大模型 | 用户自备 OpenAI 兼容 API |
| 存储 | SQLite + Chroma / 关键词回退 |
| 文档 | python-docx、pypdf |

主要 API：`POST /api/chat`、`GET /api/history`、`GET /api/knowledge/browse`、`POST /api/refinement/*`、`GET/PUT /api/settings/llm`

---

## 开源发布

推送 GitHub 前确认未提交：`.env`、`backend/data/`、`user_llm_settings.json`。详见 [docs/GITHUB-发布.md](docs/GITHUB-发布.md)。

## 许可证

MIT — 使用本软件调用大模型所产生的费用由配置 API 的一方自行承担。见 [LICENSE](LICENSE)。
