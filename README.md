# 多智能体自主调研系统 · Research Agent

> 第 12 章实战项目：模拟真实调研团队分工，多个 Agent 自主完成
> **任务解析 → 资料收集 → 分类整理 → 大纲生成 → 分章写作 → 汇总报告** 全流程。
> 配备现代化 Web 界面，SSE 实时展示多 Agent 协作过程，支持 Docker 一键部署。

![报告完成页](docs/screenshots/report.jpg)

## 功能特性

- **多 Agent 角色协作**：调度 / 资料收集 / 分析 / 写作 / 汇总五类职责，流水线编排
- **全程可视化**：左侧六步时间线实时反馈每个 Agent 的执行状态与中间产物
- **SSE 流式推送**：基于 `fetch + ReadableStream` 解析 Server-Sent Events，无需 WebSocket
- **四个结果视图**：调研报告（Markdown 渲染）、报告大纲、资料收集（相关度分数条）、分类整理
- **报告导出**：一键复制 Markdown / 下载 `.md` 文件
- **本地知识库检索**：关键词 + 向量余弦相似度双路检索；无 Embedding 服务时自动降级为本地哈希向量，离线可跑
- **容错降级**：LLM 任务解析 / 分类失败时自动回退规则实现，流程不中断
- **Docker 一键部署**：`docker compose up -d --build` 即可在 `http://localhost:8000` 访问

## 界面预览

| 调研报告 | 资料收集 | 报告大纲 |
| --- | --- | --- |
| ![报告](docs/screenshots/report.jpg) | ![资料](docs/screenshots/materials.jpg) | ![大纲](docs/screenshots/outline.jpg) |

## 系统架构

```
用户任务（Web UI）
      │  POST /api/research（SSE）
      ▼
┌─────────────────────────── pipeline.py 编排 ───────────────────────────┐
│ ① 调度Agent   task_parser.py            LLM 结构化解析（失败回退规则）      │
│ ② 收集Agent   local_search.py          local_docs 读取 + 向量余弦排序     │
│ ③ 分析Agent   document_classifier.py   LLM 结构化分类（失败回退关键词）    │
│ ④ 写作Agent   outline_generator.py     生成报告大纲                       │
│ ⑤ 写作Agent   report_writer.py          按大纲逐章生成正文                 │
│ ⑥ 汇总Agent   report_writer.merge       拼接完整 Markdown 报告            │
└──────────────────────────────────────────────────────────────────────────┘
      │  SSE 事件：stage / task / documents / classified / outline
      │           section_start / section / report / done / error
      ▼
浏览器单页（static/index.html，零 CDN 依赖，自带轻量 Markdown 渲染）
```

## 快速开始（本地 uv）

环境要求：Python 3.11、[uv](https://docs.astral.sh/uv/)

```bash
# 1. 安装依赖（自动创建 .venv 并使用 Python 3.11）
uv sync

# 2. 配置环境变量
cp .env.example .env
#   编辑 .env，填入 OPENAI_API_KEY（默认使用 DeepSeek 兼容接口）

# 3. 启动 Web 服务
uv run uvicorn server:app --host 127.0.0.1 --port 8000
```

打开 <http://127.0.0.1:8000>，输入调研目标即可。

也可以单独运行各章节脚本观察每一步的原始输出：

```bash
uv run python task_parser.py            # 12.2.1 任务解析
uv run python local_search.py           # 12.2.2 本地资料检索
uv run python web_search.py             # 12.2.3 网页搜索接口预留
uv run python document_classifier.py    # 12.3.1 资料分类
uv run python outline_generator.py      # 12.3.2 大纲生成
uv run python report_writer.py          # 12.3.3 分章节写作
```

## Docker 一键部署

```bash
# 1. 准备环境变量（容器通过 env_file 读取，.env 不会被打进镜像）
cp .env.example .env
#   填入 OPENAI_API_KEY

# 2. 构建并后台启动
docker compose up -d --build

# 3. 访问
#    http://localhost:8000

# 查看日志 / 停止
docker compose logs -f
docker compose down
```

也可以直接使用 docker 命令：

```bash
docker build -t research-agent:latest .
docker run -d --name research-agent -p 8000:8000 --env-file .env research-agent:latest
```

容器内置 `HEALTHCHECK`，健康检查接口为 `GET /api/health`。

## 环境变量

| 变量 | 必填 | 说明 |
| --- | --- | --- |
| `OPENAI_API_KEY` | 是 | LLM API Key（默认 DeepSeek） |
| `OPENAI_BASE_URL` | 否 | OpenAI 兼容接口地址，默认 `https://api.deepseek.com` |
| `OPENAI_MODEL` | 否 | 模型名，默认 `deepseek-flash` |
| `EMBEDDING_MODEL` | 否 | 配置后使用在线 Embeddings；不配置则使用本地哈希向量 |
| `SEARCH_SERVICE_URL` | 否 | 预留的联网搜索服务地址（12.2.3） |

## HTTP 接口

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `GET` | `/` | 单页 Web UI |
| `GET` | `/api/health` | 健康检查与当前模型名 |
| `POST` | `/api/research` | 执行调研，`text/event-stream` 实时推送事件 |

`POST /api/research` 请求体：

```json
{ "user_input": "调研自主智能体在企业知识管理中的应用，并生成技术分析报告", "chapter_limit": 4 }
```

## 目录结构

```
research_agent/
├── server.py                  # FastAPI 入口：静态页面 + SSE 接口 + 健康检查
├── pipeline.py                # 多 Agent 编排流水线与事件协议
├── config.py                  # 环境变量与 OpenAI 兼容客户端
├── task_parser.py             # 12.2.1 调研任务解析（规则 + LLM）
├── local_search.py            # 12.2.2 文档读取 / 关键词 / 向量检索
├── web_search.py              # 12.2.3 搜索工具抽象与 HTTP 实现（预留）
├── document_classifier.py     # 12.3.1 规则分类 + LLM 结构化分类
├── outline_generator.py       # 12.3.2 报告大纲生成
├── report_writer.py           # 12.3.3 分章节生成与汇总
├── static/
│   └── index.html             # 单页界面（原生 HTML/CSS/JS，无构建步骤）
├── local_docs/                # 本地知识库（3 篇示例资料）
├── docs/screenshots/          # README 截图
├── Dockerfile                 # Python 3.11-slim 镜像
├── docker-compose.yml         # 一键编排（含 healthcheck）
├── .dockerignore
├── .env.example
├── pyproject.toml / uv.lock   # uv 依赖管理
└── requirements.txt           # 由 uv export 生成，供 Docker 使用
```

## 技术栈

Python 3.11 · FastAPI · Uvicorn · Server-Sent Events · Pydantic · OpenAI SDK（DeepSeek 兼容）· NumPy · 原生 HTML/CSS/JavaScript · Docker / Docker Compose

## 说明

- 本项目为课程学习实战，调研资料来自 `local_docs/` 内置的三篇示例文本；`web_search.py` 中的 `http://search-service/search` 是教材预留的搜索后端占位地址，接入真实搜索服务后即可扩展联网收集能力。
- DeepSeek 当前不提供 Embeddings 接口，因此默认使用本地字符 n-gram 哈希向量（512 维 + L2 归一化）完成余弦检索，检索流程与在线 Embedding 完全一致；如需语义向量，可在 `.env` 配置兼容的 `EMBEDDING_MODEL`。
