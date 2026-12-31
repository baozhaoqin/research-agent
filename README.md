# 多智能体自主调研系统 · Research Agent

> 第 12 章实战项目：模拟真实调研团队分工，多个 Agent 自主完成
> **任务解析 → 资料收集 → 分类整理 → 大纲生成 → 分章写作 → 汇总报告** 全流程。
> 配备现代化 Web 界面，SSE 实时展示多 Agent 协作过程，支持 Docker 一键部署。

![报告完成页](docs/screenshots/report.jpg)

## 功能特性

- **任意主题可调研**：不再局限于内置 AI 教材语料——输入游戏攻略、产品对比、技术调研等任意主题，大纲与正文都围绕该主题生成
- **真实联网搜索**：内置免 Key 的 Bing 网页搜索（双查询扩展 + URL 去重，requests 失败自动回退系统 curl），结果带标题、摘要与原文链接
- **主题相关性筛选**：分析 Agent 一次调用完成「剔除跑题/同义歧义资料 + 按主题维度分类」，例如游戏主题下会自动剔除 AI 教材短文和同名歧义词条
- **大纲真正驱动写作**：LLM 生成主题化结构化大纲（章节数 2/3/4 可选），逐章作为写作标题；LLM 不可用时使用主题自适应兜底大纲，而非固定教材章节
- **来源透明 + 知识模式**：采用的联网来源在报告末尾生成「参考资料」链接；无可用资料时明确标注「模型知识生成、时效信息以官方为准」，UI 同步显示绿色/琥珀色模式横幅
- **多 Agent 角色协作**：调度 / 资料收集 / 分析 / 写作 / 汇总五类职责，流水线编排
- **全程可视化**：左侧六步时间线实时反馈每个 Agent 的执行状态与中间产物
- **SSE 流式推送**：基于 `fetch + ReadableStream` 解析 Server-Sent Events，无需 WebSocket
- **四个结果视图**：调研报告（Markdown 渲染）、报告大纲、资料收集（联网/本地徽标、相关度分数、采用/剔除状态、可点击来源）、分类整理
- **报告导出**：一键复制 Markdown / 下载 `.md` 文件
- **本地知识库检索**：关键词 + 向量余弦相似度双路检索；无 Embedding 服务时自动降级为本地哈希向量，离线可跑
- **容错降级**：联网搜索、LLM 任务解析 / 分类 / 大纲任一环节失败都自动降级，流程不中断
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
│ ① 调度Agent   task_parser.py            LLM 解析主题/子任务/搜索词（回退规则）│
│ ② 收集Agent   web_search.py + local_search.py                             │
│               Bing 联网搜索（免Key）+ local_docs 向量余弦排序              │
│ ③ 分析Agent   document_classifier.py   主题相关性筛选 + 主题化分类         │
│ ④ 写作Agent   outline_generator.py     生成主题化结构化大纲（真正驱动写作） │
│ ⑤ 写作Agent   report_writer.py          按大纲逐章生成正文（资料优先/知识补充）│
│ ⑥ 汇总Agent   report_writer.merge       标题+来源说明+正文+参考资料        │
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
uv run python web_search.py             # 12.2.3 搜索接口（教材预留服务 + Bing 实现）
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
| `SEARCH_SERVICE_URL` | 否 | 教材预留的独立搜索服务地址（12.2.3）；Web 流水线默认使用免 Key 的 Bing 抓取，不依赖此变量 |

## HTTP 接口

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `GET` | `/` | 单页 Web UI |
| `GET` | `/api/health` | 健康检查与当前模型名 |
| `POST` | `/api/research` | 执行调研，`text/event-stream` 实时推送事件 |

`POST /api/research` 请求体：

```json
{ "user_input": "部落冲突13本兵种玩法", "chapter_limit": 2 }
```

`chapter_limit` 取值 1~4。SSE 事件在原有基础上，`documents` 会推送两次（第二次带 `adopted` 采用状态），`done.stats` 额外包含 `web_sources` 与 `knowledge_mode`。

## 目录结构

```
research_agent/
├── server.py                  # FastAPI 入口：静态页面 + SSE 接口 + 健康检查
├── pipeline.py                # 多 Agent 编排流水线与事件协议
├── config.py                  # 环境变量与 OpenAI 兼容客户端
├── task_parser.py             # 12.2.1 调研任务解析（规则 + LLM）
├── local_search.py            # 12.2.2 文档读取 / 关键词 / 向量检索
├── web_search.py              # 12.2.3 搜索抽象 + 预留微服务 + 免Key Bing 搜索
├── document_classifier.py     # 12.3.1 规则分类 + LLM 结构化分类 + 主题筛选分类
├── outline_generator.py       # 12.3.2 文本大纲 + 主题化结构化大纲（驱动写作）
├── report_writer.py           # 12.3.3 主题锚定的分章节生成与汇总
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

- 联网资料来自免 Key 的 Bing 网页结果抓取（`web_search.BingSearchAgent`），结果取决于当前网络出口与 Bing 返回，摘要可能较泛；流水线会让分析 Agent 做相关性筛选，并允许写作 Agent 用自身知识补充。若联网结果均不相关或搜索不可用，报告会进入「模型知识模式」并在开头与 UI 横幅中明确提示时效风险（如游戏版本数值请以官方为准）。
- `web_search.py` 中的 `http://search-service/search` 仍是教材预留的独立搜索微服务地址，可用 `SEARCH_SERVICE_URL` 指向自建 SearXNG/爬虫/内部检索服务；`SearchAgent` 与 `BingSearchAgent` 实现同一接口，可按需替换。
- DeepSeek 当前不提供 Embeddings 接口，因此默认使用本地字符 n-gram 哈希向量（512 维 + L2 归一化）完成余弦检索，检索流程与在线 Embedding 完全一致；如需语义向量，可在 `.env` 配置兼容的 `EMBEDDING_MODEL`。
