"""12.2.1 调研任务解析。

对应教材内容：
1. 用 Pydantic 定义用户任务输入结构 ResearchTask；
2. 先用规则函数 parse_task 做轻量解析；
3. 再用大模型 parse_task_by_llm 输出结构化 JSON；
4. 把解析结果包装成统一任务对象 task_object；
5. 调度 Agent 为子任务分配执行角色。

运行：uv run python task_parser.py
"""

import json
import re

from pydantic import BaseModel

from config import MODEL_NAME, client


class ResearchTask(BaseModel):
    """用户提交的调研任务输入结构。"""

    user_input: str
    session_id: str


# ---------------------------------------------------------------------------
# 方式一：规则解析（不依赖大模型，快速验证结构）
# ---------------------------------------------------------------------------
def parse_task(user_input: str) -> dict:
    result = {
        "topic": "",
        "task_type": "",
        "output_format": "",
        "sub_tasks": [],
    }

    if "调研" in user_input:
        result["task_type"] = "research"

    if "报告" in user_input:
        result["output_format"] = "report"

    # 去掉任务指令外壳，保留真正的调研主题
    result["topic"] = (
        user_input.replace("调研", "")
        .replace("并生成技术分析报告", "")
        .strip(" ，,。；;")
    )

    result["sub_tasks"] = [
        "资料收集",
        "内容分析",
        "报告生成",
    ]
    return result


# ---------------------------------------------------------------------------
# 方式二：大模型解析（实际系统中的主流做法）
# ---------------------------------------------------------------------------
def _extract_json(text: str) -> dict:
    """从模型输出中提取 JSON，兼容 ```json 代码块包裹的情况。"""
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


def parse_task_by_llm(user_input: str) -> dict:
    prompt = f"""
请解析以下调研任务。

任务内容：
{user_input}

只返回 JSON（不要 Markdown 代码块），字段：
- topic: 去掉「调研/写报告」等指令外壳后的核心调研主题，保留用户原文中的关键限定词（如游戏名、版本、型号）
- task_type: 任务类型，如 research / howto / comparison
- output_format: 期望产出形式，如 report
- sub_tasks: 3 个左右子任务的字符串数组
- search_queries: 2 个最适合搜索引擎检索的中文查询词数组；第一个紧贴 topic 原文，
  第二个可补充「攻略/玩法/教程/最新/对比」等限定词以获取更具体的资料；不要加引号
""".strip()

    response = client.chat.completions.create(
        model=MODEL_NAME,
        messages=[
            {"role": "system", "content": "你是调研任务解析Agent。"},
            {"role": "user", "content": prompt},
        ],
        temperature=0.2,
    )
    content = response.choices[0].message.content
    return _extract_json(content)


def build_task_object(task_data: dict, task_id: str = "task_001") -> dict:
    """把解析结果包装成统一任务对象（对应教材中的 task_object）。"""
    return {
        "task_id": task_id,
        "task_status": "created",
        "planner_agent": "planner_agent",
        "current_stage": "task_parsing",
        "task_data": task_data,
    }


if __name__ == "__main__":
    user_input = "调研自主智能体在企业知识管理中的应用，并生成技术分析报告"
    session_id = "research_001"

    # 1) 任务输入结构校验
    task = ResearchTask(user_input=user_input, session_id=session_id)
    print("【1】用户提交任务 ResearchTask：")
    print(task.model_dump_json(indent=2))

    # 2) 规则解析
    rule_result = parse_task(task.user_input)
    print("\n【2】规则解析结果 parse_task：")
    print(json.dumps(rule_result, ensure_ascii=False, indent=2))

    # 3) 大模型解析（失败时回退到规则结果，保证后续流程可继续演示）
    print("\n【3】大模型解析结果 parse_task_by_llm：")
    try:
        task_info = parse_task_by_llm(task.user_input)
        print(json.dumps(task_info, ensure_ascii=False, indent=2))
    except Exception as e:
        task_info = rule_result
        print(f"大模型解析失败，回退规则结果。原因：{type(e).__name__}: {e}")

    # 4) 生成统一任务对象
    task_object = build_task_object(task_info)
    print("\n【4】统一任务对象 task_object：")
    print(json.dumps(task_object, ensure_ascii=False, indent=2))

    # 5) 调度 Agent 分配执行角色
    sub_tasks = [
        {
            "agent": "search_agent",
            "task": "收集自主智能体相关资料",
        },
        {
            "agent": "analysis_agent",
            "task": "分析企业知识管理应用场景",
        },
        {
            "agent": "writer_agent",
            "task": "生成技术分析报告",
        },
    ]
    print("\n【5】角色分配后的子任务 sub_tasks：")
    print(json.dumps(sub_tasks, ensure_ascii=False, indent=2))
