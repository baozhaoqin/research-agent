"""多智能体自主调研流水线：把 12.2 ~ 12.3 的能力串成完整流程。

阶段（对应教材 12.1 的协同流程）：
    1. 调度 Agent 解析任务（task_parser，LLM 失败回退规则）
    2. 资料收集 Agent 联网搜索（web_search.BingSearchAgent）+ 本地向量检索（local_search）
    3. 分析 Agent 围绕主题做相关性筛选与分类（document_classifier.organize_materials）
    4. 写作 Agent 生成主题化结构化大纲（outline_generator.generate_structured_outline）
    5. 写作 Agent 按大纲逐章节生成（report_writer，大纲真正驱动写作）
    6. 汇总 Agent 拼接标题、免责声明、正文与参考资料（merge_sections）

设计原则：
    - 业务逻辑不依赖 Web 框架，只通过 cb(event_dict) 往外推事件，server.py 桥接成 SSE；
    - 任意用户主题都要能工作：联网资料为主，本地教材语料仅在相关时采用；
    - 任何外部环节失败都降级而不中断：搜索失败 -> 模型知识模式，LLM 大纲失败 -> 主题兜底大纲。
"""

from __future__ import annotations

import time
from typing import Callable

import document_classifier
import local_search
import outline_generator
import report_writer
import task_parser
import web_search

EventCallback = Callable[[dict], None]

# 规则兜底分类：LLM 筛选/分类不可用时，按来源分组，保证流程不断
EXTENDED_CATEGORIES = {
    "技术架构": [
        "任务规划", "规划任务", "工具调用", "调用工具",
        "Agent", "智能体", "RAG", "向量", "检索增强",
    ],
    "企业应用": [
        "企业", "知识管理", "自动化", "办公",
    ],
    "协同系统": [
        "多Agent", "多智能体", "协同", "协作", "分工",
    ],
}

# 传给写作模型的资料上下文总长度上限（字符），控制 token 成本
MAX_CONTEXT_CHARS = 12000


def _emit(cb: EventCallback, **event) -> None:
    event.setdefault("ts", round(time.time(), 2))
    cb(event)


def _build_materials_context(materials: list[dict]) -> str:
    """把筛选后的资料组装成带编号、来源、链接的写作上下文。"""
    blocks = []
    for index, material in enumerate(materials, start=1):
        source = "联网资料" if material.get("source") == "web" else "本地知识库"
        header = f"[资料{index}]（来源：{source}；标题：{material.get('title', '')}"
        if material.get("url"):
            header += f"；链接：{material['url']}"
        header += "）"
        blocks.append(header + "\n" + (material.get("content") or "").strip())
    return "\n\n".join(blocks)[:MAX_CONTEXT_CHARS]


def run_research_pipeline(
    user_input: str,
    cb: EventCallback,
    chapter_limit: int = 4,
) -> dict:
    # ------------------------------------------------------------------
    # 1. 任务解析（调度 Agent）
    # ------------------------------------------------------------------
    _emit(cb, type="stage", stage="parse", status="start", label="调度Agent · 解析调研任务")
    try:
        task_info = task_parser.parse_task_by_llm(user_input)
        parse_source = "llm"
    except Exception as e:
        # LLM 不可用时降级为教材中的规则解析，保证流程不断
        task_info = task_parser.parse_task(user_input)
        parse_source = "rule"
        _emit(
            cb,
            type="warning",
            stage="parse",
            message=f"大模型解析失败，已回退规则解析：{type(e).__name__}: {e}",
        )
    _emit(cb, type="task", data=task_info, source=parse_source)
    _emit(cb, type="stage", stage="parse", status="done")

    topic = (task_info.get("topic") or "").strip() or user_input.strip()

    # ------------------------------------------------------------------
    # 2. 资料收集（收集 Agent：联网搜索 + 本地知识库向量检索）
    # ------------------------------------------------------------------
    _emit(cb, type="stage", stage="collect", status="start", label="收集Agent · 联网搜索与本地检索")

    materials: list[dict] = []
    web_error: str | None = None

    # 2a. 联网搜索（免 Key 的 Bing HTML 抓取；双查询 + URL 去重；失败则降级，不阻断）
    raw_queries = task_info.get("search_queries") if isinstance(task_info, dict) else None
    queries: list[str] = []
    if isinstance(raw_queries, list):
        for q in raw_queries:
            if isinstance(q, str) and q.strip() and q.strip() not in queries:
                queries.append(q.strip())
    if topic not in queries:
        queries.insert(0, topic)
    queries = queries[:2]

    seen_urls: set[str] = set()
    web_index = 0
    search_errors: list[str] = []
    for query in queries:
        try:
            web_items = web_search.search_web(query, top_k=6)
        except Exception as e:  # noqa: BLE001 - 单个查询失败不影响下一个
            search_errors.append(f"{query}: {type(e).__name__}")
            continue
        for item in web_items:
            url = (item.get("url") or "").strip()
            if url and url in seen_urls:
                continue
            if url:
                seen_urls.add(url)
            materials.append(
                {
                    "id": f"w{web_index}",
                    "source": "web",
                    "title": item.get("title", "网络资料"),
                    "content": (item.get("content") or "").strip(),
                    "url": url,
                    "score": None,
                }
            )
            web_index += 1

    if web_index == 0:
        web_error = "；".join(search_errors)[:200] or "搜索无结果"
        _emit(
            cb,
            type="warning",
            stage="collect",
            message=f"联网搜索未取得资料（{web_error}），将尝试本地资料与模型知识写作",
        )

    # 2b. 本地知识库 + 向量排序（教材 12.2 能力，始终执行）
    docs = local_search.load_local_docs()
    vector_store = [
        {
            "file_name": doc["file_name"],
            "content": doc["content"],
            "vector": local_search.build_embedding(doc["content"]),
        }
        for doc in docs
    ]
    ranked = local_search.vector_search(topic, vector_store)
    for index, item in enumerate(ranked):
        materials.append(
            {
                "id": f"l{index}",
                "source": "local",
                "title": item["file_name"],
                "content": item["content"].strip(),
                "url": "",
                "score": round(float(item["score"]), 4),
            }
        )

    _emit(cb, type="documents", data=materials)
    _emit(cb, type="stage", stage="collect", status="done")

    # ------------------------------------------------------------------
    # 3. 资料筛选与分类整理（分析 Agent：主题相关性优先）
    # ------------------------------------------------------------------
    _emit(cb, type="stage", stage="classify", status="start", label="分析Agent · 相关性筛选与分类")

    organize_source = "llm"
    try:
        organized = document_classifier.organize_materials(materials, topic)
        groups: dict[str, list[dict]] = organized["groups"]
        irrelevant_ids = set(organized.get("irrelevant_ids", []))
    except Exception as e:
        organize_source = "rule"
        _emit(
            cb,
            type="warning",
            stage="classify",
            message=f"LLM 主题筛选失败，回退按来源分组：{type(e).__name__}: {e}",
        )
        groups = {}
        web_mats = [m for m in materials if m["source"] == "web"]
        local_mats = [m for m in materials if m["source"] == "local"]
        if web_mats:
            groups["联网资料"] = web_mats
        if local_mats:
            groups["本地资料"] = local_mats
        irrelevant_ids = set()

    adopted_ids = {m["id"] for group in groups.values() for m in group}
    for material in materials:
        material["adopted"] = material["id"] in adopted_ids

    # 重新推送一次资料列表，让 UI 标注哪些资料被采用 / 因跑题被剔除（silent 不回退步骤状态）
    _emit(cb, type="documents", data=materials, silent=True)

    classified_payload = {
        category: [
            {
                "title": material.get("title") or material.get("file_name", ""),
                "content": material.get("content", ""),
                "url": material.get("url", ""),
                "source": material.get("source", ""),
            }
            for material in group
        ]
        for category, group in groups.items()
        if group
    }
    _emit(cb, type="classified", data=classified_payload, source=organize_source)
    _emit(cb, type="stage", stage="classify", status="done")

    relevant_materials = [m for m in materials if m["id"] in adopted_ids]
    web_adopted = [m for m in relevant_materials if m["source"] == "web" and m.get("url")]
    knowledge_mode = len(relevant_materials) == 0
    materials_context = _build_materials_context(relevant_materials)

    # ------------------------------------------------------------------
    # 4. 报告大纲（写作 Agent：结构化、主题化，章节数受用户选择控制）
    # ------------------------------------------------------------------
    _emit(cb, type="stage", stage="outline", status="start", label="写作Agent · 生成主题化大纲")
    try:
        structured_outline = outline_generator.generate_structured_outline(
            topic, materials_context, chapter_limit=chapter_limit
        )
        outline_source = "llm"
    except Exception as e:
        _emit(
            cb,
            type="warning",
            stage="outline",
            message=f"结构化大纲生成失败，使用主题自适应兜底大纲：{type(e).__name__}: {e}",
        )
        structured_outline = outline_generator.fallback_structured_outline(topic, chapter_limit)
        outline_source = "fallback"

    report_title = structured_outline["title"]
    chapters = structured_outline["chapters"]
    outline_text = outline_generator.build_outline_markdown(structured_outline)
    _emit(cb, type="outline", data=outline_text, source=outline_source)
    _emit(cb, type="stage", stage="outline", status="done")

    # ------------------------------------------------------------------
    # 5. 分章节生成（写作 Agent：大纲章节真正作为写作标题）
    # ------------------------------------------------------------------
    _emit(
        cb,
        type="stage",
        stage="write",
        status="start",
        label="写作Agent · 分章节生成正文",
        total=len(chapters),
    )

    sections: list[dict] = []
    for index, chapter in enumerate(chapters, start=1):
        _emit(
            cb,
            type="section_start",
            index=index,
            total=len(chapters),
            chapter=chapter,
        )
        try:
            content = report_writer.generate_section(
                chapter,
                materials_context,
                topic=topic,
                knowledge_mode=knowledge_mode,
            )
        except Exception as e:
            content = f"> 本章生成失败：{type(e).__name__}: {e}"
            _emit(
                cb,
                type="warning",
                stage="write",
                message=f"章节「{chapter}」生成失败：{e}",
            )
        section = {"chapter": chapter, "content": content}
        sections.append(section)
        _emit(cb, type="section", index=index, total=len(chapters), data=section)

    _emit(cb, type="stage", stage="write", status="done")

    # ------------------------------------------------------------------
    # 6. 汇总报告（汇总 Agent：标题 + 资料说明 + 正文 + 参考资料）
    # ------------------------------------------------------------------
    _emit(cb, type="stage", stage="merge", status="start", label="汇总Agent · 拼接完整报告")

    parts: list[str] = [f"# {report_title}", ""]
    if knowledge_mode:
        parts += [
            "> ⚠️ **资料来源说明**：本次没有检索到与该主题直接相关的可用资料"
            + ("（联网搜索不可用" + (f"：{web_error}" if web_error else "") + "）" if web_error else "（检索结果均不相关）")
            + "，以下内容由大模型基于自身知识生成。涉及游戏版本、兵种数值、最新玩法等时效性信息"
            + "可能已过时，请以官方最新版本与公告为准。",
            "",
        ]
    elif not web_adopted:
        parts += [
            "> ℹ️ **资料来源说明**：本报告主要基于本地知识库资料与模型补充知识撰写，"
            "未获取到可引用的联网来源；如需最新联网信息，可稍后重试。",
            "",
        ]

    for index, section in enumerate(sections, start=1):
        parts += [f"## {index}. {section['chapter']}", "", section["content"].strip(), ""]

    if web_adopted:
        parts += ["## 参考资料", ""]
        for index, material in enumerate(web_adopted, start=1):
            parts.append(f"{index}. [{material['title']}]({material['url']})")
        parts.append("")

    final_report = "\n".join(parts).strip()
    _emit(cb, type="report", data=final_report)
    _emit(cb, type="stage", stage="merge", status="done")

    mode = {
        "knowledge_mode": knowledge_mode,
        "web_count": len(web_adopted),
        "local_count": len([m for m in relevant_materials if m["source"] == "local"]),
        "search_ok": web_error is None,
    }

    return {
        "topic": topic,
        "task": task_info,
        "materials": materials,
        "classified": classified_payload,
        "outline": outline_text,
        "title": report_title,
        "chapters": chapters,
        "sections": sections,
        "final_report": final_report,
        "mode": mode,
    }
