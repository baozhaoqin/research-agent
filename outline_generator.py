"""12.3.2 报告大纲生成（写作 Agent）。

对应教材内容：
1. 准备分类后的资料 classified_docs；
2. 构建大纲生成 Prompt（结构清晰 / 含章节标题 / 体现技术分析逻辑 / 中文）；
3. 调用写作 Agent（temperature=0.3）生成文本大纲；
4. 进一步沉淀为结构化 JSON：{"title": ..., "chapters": [...]}。

运行：uv run python outline_generator.py
"""

import json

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
