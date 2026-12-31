"""12.2.3 网页搜索接口预留。

对应教材内容：
1. WebSearchTool 定义统一搜索接口 search(query, top_k)；
2. SearchAgent 通过 HTTP POST 调用独立搜索服务（教材占位地址
   http://search-service/search），为后续接入搜索引擎/爬虫/内部检索预留；
3. 把不同来源的搜索结果统一封装为
   {"source": "web_search", "title": ..., "content": ...}，
   统一多 Agent 之间的数据流。

注意：http://search-service/search 是教材中的占位服务，本机没有该后端，
直接调用会连接失败（这正是“接口预留”的预期状态）。
本模块额外提供 MockSearchAgent 返回教材示例数据，用于在无后端时验证
返回结构与格式化逻辑。

运行：uv run python web_search.py
"""

import requests

from config import SEARCH_SERVICE_URL


class WebSearchTool:
    """搜索工具统一接口，后续各类搜索实现都遵循该签名。"""

    def search(self, query: str, top_k: int = 5):
        raise NotImplementedError


class SearchAgent(WebSearchTool):
    """联网搜索 Agent：通过 HTTP 调用搜索服务。"""

    def __init__(self, endpoint: str = SEARCH_SERVICE_URL, timeout: int = 10):
        self.endpoint = endpoint
        self.timeout = timeout

    def search(self, query: str, top_k: int = 5):
        payload = {
            "query": query,
            "top_k": top_k,
        }
        response = requests.post(
            self.endpoint,
            json=payload,
            timeout=self.timeout,
        )
        response.raise_for_status()
        return response.json()


class MockSearchAgent(WebSearchTool):
    """本地模拟搜索服务，返回教材中的示例结果，便于离线验证数据流。"""

    def search(self, query: str, top_k: int = 5):
        return {
            "results": [
                {
                    "title": "自主智能体在企业中的应用",
                    "url": "https://example.com/agent",
                    "summary": "自主智能体正在逐渐应用于知识管理与自动化办公。",
                },
                {
                    "title": "企业AI知识库系统",
                    "url": "https://example.com/rag",
                    "summary": "RAG与多Agent系统正在推动企业知识服务升级。",
                },
            ][:top_k]
        }


def format_search_results(result: dict) -> list[dict]:
    """把搜索服务原始返回统一封装为多 Agent 数据流格式。"""
    formatted_results = []
    for item in result.get("results", []):
        formatted_results.append(
            {
                "source": "web_search",
                "title": item["title"],
                "content": item["summary"],
            }
        )
    return formatted_results


if __name__ == "__main__":
    query = "自主智能体 企业知识管理"

    # 1) 用 Mock 服务验证完整数据流（对应教材的返回结果与结构化封装）
    print("【1】MockSearchAgent 模拟搜索：", query)
    mock_agent = MockSearchAgent()
    raw_result = mock_agent.search(query)
    print("原始返回：")
    print(raw_result)

    formatted_results = format_search_results(raw_result)
    print("\n统一封装后的 formatted_results：")
    for item in formatted_results:
        print(item)

    # 2) 真实搜索 Agent 调用（接口已预留；占位后端未启动时会捕获连接错误）
    print("\n【2】SearchAgent 调用预留搜索服务：", SEARCH_SERVICE_URL)
    search_agent = SearchAgent()
    try:
        real_result = search_agent.search(query)
        print(format_search_results(real_result))
    except requests.RequestException as e:
        print(
            "搜索服务暂不可用（接口已按教材预留，属预期）：\n"
            f"  {type(e).__name__}: {str(e)[:200]}\n"
            "后续启动真实搜索后端，或把 SEARCH_SERVICE_URL 指向可用服务即可直接接通。"
        )
