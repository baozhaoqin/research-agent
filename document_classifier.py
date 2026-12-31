"""12.3.1 资料分类整理（分析 Agent 的第一步）。

对应教材内容：
1. 准备资料数据 documents（title + content）；
2. 定义分类规则 categories（分类名 -> 关键词列表）；
3. classify_documents 按关键词把资料归入不同分类；
4. 复杂场景下用大模型完成分类整理。

运行：uv run python document_classifier.py
"""

import json
import re

from config import MODEL_NAME, client

# ---------------------------------------------------------------------------
# 准备资料数据
# ---------------------------------------------------------------------------
documents = [
    {
        "title": "自主智能体技术架构",
        "content": "自主智能体具备任务规划与工具调用能力。",
    },
    {
        "title": "企业知识管理系统",
        "content": "企业正在利用AI实现知识管理自动化。",
    },
    {
        "title": "多Agent协同机制",
        "content": "多个智能体可以协同完成复杂任务。",
    },
]

# ---------------------------------------------------------------------------
# 分类规则：分类名 -> 命中关键词
# ---------------------------------------------------------------------------
categories = {
    "技术架构": [
        "任务规划",
        "工具调用",
        "Agent",
    ],
    "企业应用": [
        "企业",
        "知识管理",
        "自动化",
    ],
    "协同系统": [
        "多Agent",
        "协同",
    ],
}


def classify_documents(documents: list[dict], categories: dict) -> dict:
    """按关键词规则把文档分类；一篇文档命中每个分类的第一个关键词后即停止。"""
    results = {}
    for category in categories:
        results[category] = []

    for doc in documents:
        content = doc["content"]
        for category, keywords in categories.items():
            for keyword in keywords:
                if keyword in content:
                    results[category].append(doc)
                    break

    return results


def classify_documents_by_llm(
    documents: list[dict],
    directions: list[str] | None = None,
) -> str:
    """把分类整理交给大语言模型完成，返回模型的文本结果。"""
    if directions is None:
        directions = ["技术架构", "行业应用", "协同机制"]

    prompt = f"""
请对以下资料进行分类整理。

资料内容：
{json.dumps(documents, ensure_ascii=False, indent=2)}

分类方向：
{chr(10).join(directions)}
""".strip()

    response = client.chat.completions.create(
        model=MODEL_NAME,
        messages=[
            {"role": "system", "content": "你是调研资料分析Agent，负责资料分类整理。"},
            {"role": "user", "content": prompt},
        ],
        temperature=0.2,
    )
    return response.choices[0].message.content


# ---------------------------------------------------------------------------
# 生产路径：大模型结构化分类（供 Web 编排流水线 pipeline.py 调用）
# ---------------------------------------------------------------------------
STRUCTURED_DIRECTIONS = ["技术架构", "企业应用", "协同系统"]


def _extract_json_object(text: str) -> dict:
    """从模型输出中提取 JSON 对象，兼容 ```json 代码块包裹。"""
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", text, flags=re.S)
        if not match:
            raise
        return json.loads(match.group(0))


def classify_documents_structured(
    documents: list[dict],
    directions: list[str] | None = None,
) -> dict:
    """让分析 Agent 把资料归入指定方向，返回 {类别名: [原始文档, ...]}。

    与 classify_documents_by_llm 返回自由文本不同，这里强制模型返回 JSON，
    供 UI「分类整理」Tab 与后续流水线直接消费；每篇文档至少归入一个类别。
    """
    if directions is None:
        directions = STRUCTURED_DIRECTIONS

    catalog = [
        {
            "index": i,
            "title": d.get("title") or d.get("file_name", f"doc_{i}"),
            "content": d.get("content", ""),
        }
        for i, d in enumerate(documents)
    ]

    prompt = f"""
请把下面 {len(catalog)} 篇调研资料分类整理。

资料列表（JSON）：
{json.dumps(catalog, ensure_ascii=False, indent=2)}

候选分类方向：{"、".join(directions)}

要求：
1. 只返回 JSON，不要输出解释文字或 Markdown 代码块；
2. JSON 格式为 {{"categories": [{{"name": "分类名", "indexes": [资料序号]}}]}}；
3. 每篇资料至少归入一个最贴切的分类，允许一篇资料进入多个分类；
4. 分类名优先使用候选方向中的名称，确有必要时可新增简洁的中文分类名。
""".strip()

    response = client.chat.completions.create(
        model=MODEL_NAME,
        messages=[
            {"role": "system", "content": "你是调研资料分析Agent，负责准确、稳定地输出结构化分类结果。"},
            {"role": "user", "content": prompt},
        ],
        temperature=0.1,
    )
    payload = _extract_json_object(response.choices[0].message.content)

    results: dict[str, list[dict]] = {name: [] for name in directions}
    for group in payload.get("categories", []):
        name = str(group.get("name", "未命名分类")).strip() or "未命名分类"
        results.setdefault(name, [])
        for idx in group.get("indexes", []):
            if isinstance(idx, int) and 0 <= idx < len(documents):
                results[name].append(documents[idx])

    if not any(results.values()):
        raise ValueError("LLM 返回的分类结果为空")
    return results


if __name__ == "__main__":
    # 1) 规则分类
    classified_docs = classify_documents(documents, categories)
    print("【1】规则分类结果 classify_documents：")
    print(json.dumps(classified_docs, ensure_ascii=False, indent=2))

    # 2) 结构化摘要输出（对应教材终端输出）
    print("\n【2】分类摘要：")
    for category, docs in classified_docs.items():
        print(f"\n分类：{category}")
        for doc in docs:
            print(f"- {doc['title']}")

    # 3) 大模型分类
    print("\n【3】大模型分类结果 classify_documents_by_llm：")
    try:
        llm_result = classify_documents_by_llm(documents)
        print(llm_result)
    except Exception as e:
        print(f"大模型分类失败：{type(e).__name__}: {e}")
