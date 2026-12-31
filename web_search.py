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

import base64
import html as html_lib
import re
import shutil
import subprocess
import time
from urllib.parse import parse_qs, urlparse

import requests

from config import SEARCH_SERVICE_URL

# 浏览器样式请求头：部分站点会拦截默认的 python-requests UA
_BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
}


class WebSearchTool:
    """搜索工具统一接口，后续各类搜索实现都遵循该签名。"""

    def search(self, query: str, top_k: int = 5):
        raise NotImplementedError


def _http_get_text(url: str, params: dict | None = None, timeout: int = 15, tries: int = 3) -> str:
    """GET 网页文本：requests 失败（本机 OpenSSL 偶发 SSL EOF）时回退系统 curl。"""
    prepared = requests.Request("GET", url, params=params, headers=_BROWSER_HEADERS).prepare()
    full_url = prepared.url or url

    last_exc: Exception | None = None
    for attempt in range(tries):
        try:
            response = requests.get(full_url, headers=_BROWSER_HEADERS, timeout=timeout)
            response.raise_for_status()
            return response.text
        except requests.RequestException as exc:
            last_exc = exc
            time.sleep(1.2 * (attempt + 1))

    curl_bin = shutil.which("curl")
    if curl_bin:
        proc = subprocess.run(
            [
                curl_bin, "--ssl-no-revoke", "-sS", "--max-time", str(timeout),
                "-A", _BROWSER_HEADERS["User-Agent"],
                "-H", "Accept-Language: zh-CN,zh;q=0.9",
                full_url,
            ],
            capture_output=True,
        )
        if proc.returncode == 0 and proc.stdout:
            return proc.stdout.decode("utf-8", errors="replace")

    raise last_exc or RuntimeError("HTTP GET 失败且无 curl 可用")


def _decode_bing_redirect(href: str) -> str:
    """把 Bing 的 /ck/a?...&u=a1<base64> 跳转链接还原成真实目标 URL。"""
    try:
        parsed = urlparse(href)
        if parsed.netloc.endswith("bing.com") and parsed.path.startswith("/ck/a"):
            u = parse_qs(parsed.query).get("u", [""])[0]
            if u.startswith("a1"):
                raw = u[2:]
                raw += "=" * (-len(raw) % 4)
                return base64.urlsafe_b64decode(raw).decode("utf-8", errors="replace")
    except Exception:
        return href
    return href


class BingSearchAgent(WebSearchTool):
    """免 Key 的 Bing 网页搜索 Agent：抓取 HTML 结果页并解析标题/链接/摘要。

    作为教材预留 SearchAgent（独立搜索微服务）之外的开箱即用实现，
    让任意调研主题（包括教材语料之外的话题）都能拿到真实联网资料。
    """

    SEARCH_URL = "https://cn.bing.com/search"

    def search(self, query: str, top_k: int = 6):
        html_text = _http_get_text(
            self.SEARCH_URL,
            params={"q": query, "setlang": "zh-CN", "mkt": "zh-CN", "count": str(top_k + 3)},
        )
        results: list[dict] = []
        # 按自然结果块切分（每个 li.b_algo 为一条结果）
        chunks = re.split(r'<li\s+class="b_algo"', html_text)[1:]
        for chunk in chunks:
            link_match = re.search(
                r'<h2[^>]*>\s*<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>',
                chunk, flags=re.S,
            )
            if not link_match:
                continue
            url = _decode_bing_redirect(html_lib.unescape(link_match.group(1)))
            title = html_lib.unescape(re.sub(r"<[^>]+>", "", link_match.group(2))).strip()

            snippet = ""
            snip_match = (
                re.search(r'<p[^>]*class="b_lineclamp[^"]*"[^>]*>(.*?)</p>', chunk, flags=re.S)
                or re.search(r'<div[^>]*class="b_caption".*?<p[^>]*>(.*?)</p>', chunk, flags=re.S)
                or re.search(r'<p[^>]*class="b_algoSlug"[^>]*>(.*?)</p>', chunk, flags=re.S)
                or re.search(r"<p[^>]*>(.*?)</p>", chunk, flags=re.S)
            )
            if snip_match:
                snippet = html_lib.unescape(re.sub(r"<[^>]+>", "", snip_match.group(1))).strip()
                snippet = re.sub(r"\s+", " ", snippet)

            if title and url.startswith("http"):
                results.append({"title": title, "url": url, "summary": snippet[:500]})
            if len(results) >= top_k:
                break
        return {"results": results}


def search_web(query: str, top_k: int = 6) -> list[dict]:
    """流水线使用的一站式联网搜索入口，返回统一资料结构（含 url）。"""
    raw = BingSearchAgent().search(query, top_k=top_k)
    return format_search_results(raw)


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
                "title": item.get("title", "未命名资料"),
                "content": item.get("summary", ""),
                "url": item.get("url", ""),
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
