"""12.3.2 报告大纲生成（写作 Agent）。

对应教材内容：
1. 准备分类后的资料 classified_docs；
2. 构建大纲生成 Prompt（结构清晰 / 含章节标题 / 体现技术分析逻辑 / 中文）；
3. 调用写作 Agent（temperature=0.3）生成文本大纲；
4. 进一步沉淀为结构化 JSON：{"title": ..., "chapters": [...]}。

运行：uv run python outline_generator.py
"""

import json
import re

from config import MODEL_NAME, client

# ---------------------------------------------------------------------------
# 分类后的资料（承接 12.3.1 的输出形态）
# ---------------------------------------------------------------------------
classified_docs = {
    "技术架构": [
        "自主智能体具备任务规划与工具调用能力。",
        "多Agent系统能够实现复杂任务协同。",
    ],
    "行业应用": [
        "企业正在利用AI实现知识管理自动化。",
        "智能体系统开始应用于办公与数据分析场景。",
    ],
    "发展趋势": [
        "自主智能体正在向长期记忆与自主执行方向发展。",
    ],
}

# 教材给出的结构化大纲（系统最终沉淀的统一结构，供后续分章节生成使用）
report_outline = {
    "title": "自主智能体在企业知识管理中的应用研究",
    "chapters": [
        "行业背景与技术发展现状",
        "自主智能体技术架构分析",
        "企业知识管理中的应用场景",
        "多智能体系统在企业中的应用价值",
        "当前技术问题与挑战",
        "未来发展方向",
        "总结",
    ],
}


def build_outline_prompt(docs: dict) -> str:
    return f"""
请根据以下资料生成一份技术调研报告大纲。

资料内容：
{docs}

要求：
1. 结构清晰；
2. 包含章节标题；
3. 体现技术分析逻辑；
4. 使用中文输出。
""".strip()


def generate_outline(docs: dict) -> str:
    """调用写作 Agent 生成文本版报告大纲。"""
    prompt = build_outline_prompt(docs)

    response = client.chat.completions.create(
        model=MODEL_NAME,
        messages=[
            {"role": "system", "content": "你是技术调研报告写作Agent。"},
            {"role": "user", "content": prompt},
        ],
        temperature=0.3,
    )
    return response.choices[0].message.content


# ---------------------------------------------------------------------------
# 生产路径：主题驱动的结构化大纲（pipeline.py 用它真正驱动分章写作）
# ---------------------------------------------------------------------------
def _extract_json_object(text: str) -> dict:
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


def fallback_structured_outline(topic: str, chapter_limit: int = 4) -> dict:
    """LLM 不可用时的主题自适应兜底大纲（不再绑定 AI 教材的固定章节）。"""
    n = max(1, min(int(chapter_limit), 4))
    templates = [
        f"{topic}：主题概述与核心概念",
        f"{topic}：关键要点与主流方案梳理",
        f"{topic}：实用方法、实战步骤与建议",
        f"{topic}：注意事项、常见误区与总结",
    ]
    return {"title": f"{topic}调研报告", "chapters": templates[:n]}


def generate_structured_outline(topic: str, materials_text: str, chapter_limit: int = 4) -> dict:
    """围绕用户主题 + 已筛选资料生成 {"title": ..., "chapters": [...]}。

    章节数量严格等于 chapter_limit（UI 的 2/3/4 章选择），且章节标题必须具体、
    紧扣主题，避免生成放之四海皆准的「行业背景与发展现状」式模板标题。
    """
    n = max(1, min(int(chapter_limit), 4))
    prompt = f"""
你是调研报告写作 Agent。请为下面的调研主题设计一份中文调研报告大纲。

调研主题：
{topic}

已收集并筛选的参考资料（可能为空或较简略）：
{materials_text[:6000] if materials_text else "（无可用资料，按主题本身的知识体系设计）"}

要求：
1. 只返回 JSON，不要输出解释或 Markdown 代码块：{{"title": "报告标题", "chapters": ["章节1", "章节2"]}}；
2. chapters 必须恰好包含 {n} 个章节标题；
3. 每个章节标题简洁有力（建议不超过 22 个汉字，可在标题中用一个短语点出核心角度，
   详细要点留给正文），且必须紧扣「{topic}」的核心方面（例如游戏玩法类主题可按
   「主流流派与兵种搭配 / 具体打法与操作步骤 / 资源与升级优先级 / 常见误区与实战建议」
   等角度设计），不要使用与主题无关的通用行业模板，也不要把多个要点塞进一个过长标题；
4. 报告标题简洁明确，包含调研主题。
""".strip()

    response = client.chat.completions.create(
        model=MODEL_NAME,
        messages=[
            {"role": "system", "content": "你是资深调研写作 Agent，擅长围绕任意主题设计结构清晰、切实可用的报告大纲，只输出合法 JSON。"},
            {"role": "user", "content": prompt},
        ],
        temperature=0.3,
    )
    payload = _extract_json_object(response.choices[0].message.content)

    title = str(payload.get("title") or f"{topic}调研报告").strip()
    chapters = [str(c).strip() for c in (payload.get("chapters") or []) if str(c).strip()]

    if len(chapters) < n:
        # 模型给少了：用兜底模板补齐
        fallback = fallback_structured_outline(topic, n)["chapters"]
        chapters += fallback[len(chapters):n]
    chapters = chapters[:n]
    return {"title": title, "chapters": chapters}


def build_outline_markdown(structured: dict) -> str:
    """把结构化大纲渲染成「报告大纲」Tab 展示用的 Markdown 文本。"""
    lines = [f"**报告标题：** {structured['title']}", "", f"**章节安排（共 {len(structured['chapters'])} 章）：**", ""]
    for i, chapter in enumerate(structured["chapters"], start=1):
        lines.append(f"{i}. {chapter}")
    return "\n".join(lines)


if __name__ == "__main__":
    # 1) 写作 Agent 生成文本大纲
    print("【1】写作 Agent 生成的报告大纲：")
    try:
        outline_text = generate_outline(classified_docs)
        print(outline_text)
    except Exception as e:
        print(f"大纲生成失败：{type(e).__name__}: {e}")

    # 2) 结构化 JSON 大纲（后续章节生成与状态控制都基于它）
    print("\n【2】结构化大纲 report_outline：")
    print(json.dumps(report_outline, ensure_ascii=False, indent=2))
