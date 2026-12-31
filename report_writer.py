"""12.3.3 分章节内容生成（写作 Agent + 汇总 Agent）。

对应教材内容：
1. 准备报告大纲 outline 与资料上下文 research_context；
2. generate_section 按“章节标题 + 资料”生成单个章节；
3. 循环大纲生成全部章节 report_sections；
4. 汇总 Agent 把各章节拼接为 final_report；
5. 用 chapter_status 做章节状态控制（finished / running）。

运行：uv run python report_writer.py
"""

import json

from config import MODEL_NAME, client

# ---------------------------------------------------------------------------
# 报告大纲（本节演示用前四章，完整七章见 outline_generator.report_outline）
# ---------------------------------------------------------------------------
outline = [
    "行业背景与技术发展现状",
    "自主智能体技术架构分析",
    "企业知识管理中的应用场景",
    "多智能体系统在企业中的应用价值",
]

# 资料上下文（来自资料收集与分类整理阶段的关键信息）
research_context = """
自主智能体具备任务规划、工具调用以及状态管理能力。
多Agent系统能够通过角色分工完成复杂任务。
企业正在利用AI实现知识管理与自动化办公。
RAG系统能够提升知识检索与问答准确率。
""".strip()


def generate_section(
    chapter_title: str,
    context: str,
    topic: str | None = None,
    knowledge_mode: bool = False,
) -> str:
    """写作 Agent：根据章节标题与资料上下文生成一个章节的正文。

    topic 非空时进入「主题调研模式」：全文围绕用户主题展开，资料只作为事实依据，
    资料与主题无关时忽略资料、改用模型自身知识，避免被语料中的其他领域内容带偏；
    knowledge_mode=True 表示没有检索到任何可用资料，需显式依赖模型内置知识并提示时效。
    """
    topic_line = f"调研主题：{topic}\n" if topic else ""
    if knowledge_mode:
        evidence_rule = (
            "当前没有检索到任何可用参考资料。请完全依据你自身可靠的知识储备撰写本章，"
            "内容要具体、可操作；涉及游戏版本、兵种数值、最新玩法等时效性信息时，"
            "必须提醒读者「以官方最新版本/公告为准」；不要编造具体的网址、补丁编号或精确数据。"
        )
    else:
        evidence_rule = (
            "请优先依据【参考资料】中的事实进行综合、归纳和展开（可补充你掌握的可靠背景知识），"
            "但严禁照抄堆砌；如果参考资料与调研主题无关或存在矛盾，直接忽略无关部分，"
            "围绕主题用自身知识完成本章，绝不能被无关资料带偏到其他主题。"
        )

    prompt = f"""
请生成一份中文调研报告的其中一个章节。

{topic_line}章节标题：
{chapter_title}

【参考资料】
{context if context and context.strip() else "（无）"}

写作要求：
1. {evidence_rule}
2. 全章必须紧扣「{topic or chapter_title}」与本章标题，不要输出与主题无关的背景套话；
3. 结构清晰、内容充实（建议 600~1000 字），使用 Markdown：小节标题用 ### （不要重复生成本章的一/二级总标题），合理使用列表、表格、加粗；
4. 使用正式、准确、可直接阅读的中文报告风格；
5. 不要虚构参考资料中不存在的来源、链接或引文。
""".strip()

    response = client.chat.completions.create(
        model=MODEL_NAME,
        messages=[
            {"role": "system", "content": "你是资深调研写作Agent，擅长围绕任意主题基于证据写出切题、结构清晰的中文报告章节。"},
            {"role": "user", "content": prompt},
        ],
        temperature=0.4,
    )
    return response.choices[0].message.content


def generate_all_sections(chapters: list[str], context: str) -> list[dict]:
    """按大纲逐章生成，返回统一结构 [{"chapter": ..., "content": ...}]。"""
    report_sections = []
    for index, chapter in enumerate(chapters, start=1):
        print(f"  ...正在生成第 {index}/{len(chapters)} 章：{chapter}")
        content = generate_section(chapter, context)
        report_sections.append(
            {
                "chapter": chapter,
                "content": content,
            }
        )
    return report_sections


def merge_sections(report_sections: list[dict]) -> str:
    """汇总 Agent：把多个章节拼接为完整报告。"""
    final_report = ""
    for section in report_sections:
        final_report += section["content"] + "\n\n"
    return final_report.strip()


if __name__ == "__main__":
    # 1) 先生成单个章节验证效果（对应教材中的演示调用）
    print("【1】单章节生成演示：自主智能体技术架构分析")
    chapter_result = generate_section(
        "自主智能体技术架构分析",
        research_context,
    )
    print(chapter_result)

    # 2) 循环生成全部章节
    print("\n【2】按大纲循环生成全部章节 report_sections：")
    report_sections = generate_all_sections(outline, research_context)
    print(json.dumps(report_sections, ensure_ascii=False, indent=2)[:3000])
    print(f"\n  （共 {len(report_sections)} 章，完整内容见下方汇总报告）")

    # 3) 汇总拼接为完整报告
    print("\n【3】汇总后的完整报告 final_report：")
    final_report = merge_sections(report_sections)
    print(final_report)

    # 4) 章节状态控制
    chapter_status = {chapter: "finished" for chapter in outline}
    print("\n【4】实际章节状态 chapter_status：")
    print(json.dumps(chapter_status, ensure_ascii=False, indent=2))

    # 教材中生成过程里的状态示例（用于理解 running -> finished 的状态流转）
    textbook_status = {
        "行业背景与技术发展现状": "finished",
        "自主智能体技术架构分析": "finished",
        "企业知识管理中的应用场景": "running",
    }
    print("\n教材示例（生成过程中的中间状态）：")
    print(json.dumps(textbook_status, ensure_ascii=False, indent=2))
