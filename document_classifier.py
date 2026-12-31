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


def organize_materials(materials: list[dict], topic: str) -> dict:
    """主题驱动的资料筛选 + 分类（Web 流水线生产路径）。

    与 classify_documents_structured 固定候选方向不同，这里围绕用户的真实调研
    主题工作：剔除与主题无关的资料（例如游戏主题下的 AI 教材短文），分类名也由
    主题自身决定（如「主流流派 / 兵种搭配 / 操作思路」），避免所有任务都被套进
    「技术架构 / 企业应用」的模板。

    返回：
        {
          "groups": {分类名: [原始 material dict, ...]},
          "irrelevant_ids": [被判定不相关的 material id, ...],
        }
    """
    catalog = [
        {
            "id": m.get("id", f"m{i}"),
            "title": m.get("title", ""),
            "source": m.get("source", ""),
            "content": (m.get("content") or "")[:600],
        }
        for i, m in enumerate(materials)
    ]
    valid_ids = {c["id"] for c in catalog}

    prompt = f"""
你是调研资料分析 Agent。本次调研主题是：
「{topic}」

下面是收集到的 {len(catalog)} 条资料（JSON，含 id/title/source/content）：
{json.dumps(catalog, ensure_ascii=False, indent=2)}

请完成两件事：
1. 相关性筛选：判断每条资料是否与「{topic}」相关且有参考价值。
   - 以下情况属于【不相关】，id 放入 irrelevant_ids：同名歧义词条（例如主题是游戏
     《部落冲突》时，"部落"的汉语词语释义、魔兽世界的"部落"阵营、COC 符合性证书、
     COC 跑团等）、其他领域内容、与主题完全无关的页面；
   - 以下情况属于【相关】，不要因为摘要较短或只是网站首页而剔除：主题的官方网站/官方
     支持页、该主题的攻略站/百科/资料站/工具站/导航站（即使摘要是站点介绍），它们可作为
     权威入口与延伸阅读，统一归入「官方与攻略入口」之类的分类即可；
2. 分类：把相关资料按主题自身的维度分组，分类名必须贴合主题（例如游戏攻略类主题可用
   「官方与攻略入口」「主流流派」「兵种/配兵」「操作与打法」「工具与数据」等；技术类主题
   再用技术维度），不要套用与主题无关的固定分类模板。

只返回 JSON，不要输出解释或 Markdown 代码块，格式：
{{
  "categories": [{{"name": "贴合主题的分类名", "ids": ["资料id"]}}],
  "irrelevant_ids": ["资料id"]
}}

要求：
- ids 必须来自上面资料的 id，不得编造；
- 每条相关资料至少进入一个分类，允许进入多个分类；
- 如果全部资料确实都与主题无关，categories 返回空数组，所有 id 放入 irrelevant_ids。
""".strip()

    response = client.chat.completions.create(
        model=MODEL_NAME,
        messages=[
            {"role": "system", "content": "你是调研资料分析Agent，负责围绕调研主题准确筛选与分类资料，只输出合法 JSON。"},
            {"role": "user", "content": prompt},
        ],
        temperature=0.1,
    )
    payload = _extract_json_object(response.choices[0].message.content)

    by_id = {m.get("id", f"m{i}"): m for i, m in enumerate(materials)}
    irrelevant_ids: list[str] = []
    for mid in payload.get("irrelevant_ids", []) or []:
        mid = str(mid)
        if mid in valid_ids:
            irrelevant_ids.append(mid)

    groups: dict[str, list[dict]] = {}
    categorized: set[str] = set()
    for group in payload.get("categories", []) or []:
        name = str(group.get("name", "未命名分类")).strip() or "未命名分类"
        for mid in group.get("ids", []) or []:
            mid = str(mid)
            if mid in by_id and mid not in irrelevant_ids:
                groups.setdefault(name, [])
                if by_id[mid] not in groups[name]:
                    groups[name].append(by_id[mid])
                categorized.add(mid)

    # 模型漏分类但未标记不相关的资料：收入「其他相关资料」，避免无故丢失
    for mid, mat in by_id.items():
        if mid not in categorized and mid not in irrelevant_ids:
            groups.setdefault("其他相关资料", []).append(mat)

    return {"groups": groups, "irrelevant_ids": irrelevant_ids}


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
