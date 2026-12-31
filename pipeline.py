"""多智能体自主调研流水线：把 12.2 ~ 12.3 的能力串成完整流程。

阶段（对应教材 12.1 的协同流程）：
    1. 调度 Agent 解析任务（task_parser，LLM 失败回退规则）
    2. 资料收集 Agent 检索本地知识库（local_search，向量排序）
    3. 分析 Agent 分类整理（document_classifier，规则分类）
    4. 写作 Agent 生成报告大纲（outline_generator）
    5. 写作 Agent 分章节生成（report_writer）
    6. 汇总 Agent 拼接完整报告（merge_sections）

每个关键节点通过 cb(event_dict) 向外推送事件，server.py 再以 SSE 转给 UI。
"""

from __future__ import annotations

import time
from typing import Callable

import document_classifier
import local_search
import outline_generator
import report_writer
import task_parser
from report_writer import outline as DEFAULT_OUTLINE

EventCallback = Callable[[dict], None]

# 规则兜底分类：在教材关键词基础上补充 local_docs 短文本的同义/逆序表达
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


def _emit(cb: EventCallback, **event) -> None:
    event.setdefault("ts", round(time.time(), 2))
    cb(event)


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

    topic = task_info.get("topic") or user_input

    # ------------------------------------------------------------------
    # 2. 资料收集（资料收集 Agent：本地知识库 + 向量检索）
    # ------------------------------------------------------------------
    _emit(cb, type="stage", stage="collect", status="start", label="收集Agent · 检索本地资料")
    docs = local_search.load_local_docs()

    # 用本地向量构建内存知识库（未配置 EMBEDDING_MODEL 时为哈希向量，零外部依赖）
    vector_store = [
        {
            "file_name": doc["file_name"],
            "content": doc["content"],
            "vector": local_search.build_embedding(doc["content"]),
        }
        for doc in docs
    ]
    ranked = local_search.vector_search(topic, vector_store)
    materials = [
        {
            "title": item["file_name"],
            "content": item["content"].strip(),
            "score": round(float(item["score"]), 4),
        }
        for item in ranked
    ]
    _emit(cb, type="documents", data=materials)
    _emit(cb, type="stage", stage="collect", status="done")

    # ------------------------------------------------------------------
    # 3. 资料分类整理（分析 Agent）
    # ------------------------------------------------------------------
    _emit(cb, type="stage", stage="classify", status="start", label="分析Agent · 资料分类整理")
    # 主路径：LLM 结构化分类（返回 {类别: [文档]}）；失败时回退扩展关键词规则
    try:
        classified_raw = document_classifier.classify_documents_structured(docs)
        classify_source = "llm"
    except Exception as e:
        classify_source = "rule"
        _emit(
            cb,
            type="warning",
            stage="classify",
            message=f"LLM 分类失败，回退关键词规则分类：{type(e).__name__}: {e}",
        )
        classified_raw = document_classifier.classify_documents(docs, EXTENDED_CATEGORIES)

    classified = {
        category: [
            {
                "title": doc.get("title") or doc.get("file_name"),
                "content": doc["content"].strip(),
            }
            for doc in group
        ]
        for category, group in classified_raw.items()
        if group  # 过滤掉当前语料下没有文档的空分类，避免 UI 出现 0 篇分组
    }
    _emit(cb, type="classified", data=classified, source=classify_source)
    _emit(cb, type="stage", stage="classify", status="done")

    # ------------------------------------------------------------------
    # 4. 报告大纲（写作 Agent）
    # ------------------------------------------------------------------
    _emit(cb, type="stage", stage="outline", status="start", label="写作Agent · 生成报告大纲")
    outline_input = {
        category: [item["content"] for item in items]
        for category, items in classified.items()
    }
    try:
        outline_text = outline_generator.generate_outline(outline_input)
    except Exception as e:
        outline_text = f"（大纲生成失败：{type(e).__name__}: {e}，改用内置章节继续）"
        _emit(cb, type="warning", stage="outline", message=outline_text)
    _emit(cb, type="outline", data=outline_text)
    _emit(cb, type="stage", stage="outline", status="done")

    # ------------------------------------------------------------------
    # 5. 分章节生成（写作 Agent）
    # ------------------------------------------------------------------
    chapters = DEFAULT_OUTLINE[: max(1, min(chapter_limit, len(DEFAULT_OUTLINE)))]
    context = "\n".join(f"{m['title']}：{m['content']}" for m in materials)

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
            content = report_writer.generate_section(chapter, context)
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
    # 6. 汇总报告（汇总 Agent）
    # ------------------------------------------------------------------
    _emit(cb, type="stage", stage="merge", status="start", label="汇总Agent · 拼接完整报告")
    final_report = report_writer.merge_sections(sections)
    _emit(cb, type="report", data=final_report)
    _emit(cb, type="stage", stage="merge", status="done")

    return {
        "topic": topic,
        "task": task_info,
        "materials": materials,
        "classified": classified,
        "outline": outline_text,
        "chapters": chapters,
        "sections": sections,
        "final_report": final_report,
    }
