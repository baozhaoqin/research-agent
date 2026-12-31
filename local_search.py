"""12.2.2 本地资料检索。

对应教材内容：
1. 准备 local_docs/ 资料目录（agent_intro / rag_system / enterprise_ai）；
2. load_local_docs 读取全部 txt 文档；
3. keyword_search 基础关键词检索；
4. build_embedding 构建文本向量，vector_store 保存本地知识向量；
5. cosine_similarity 余弦相似度检索并按分数排序。

说明：教材使用 OpenAI text-embedding-3-small，当前 .env 接入的 DeepSeek
没有 Embeddings 接口（实测 404）。因此：
- 在 .env 配置 EMBEDDING_MODEL 时，走 OpenAI 兼容在线向量接口（教材原路径）；
- 未配置时使用零依赖的本地字符 n-gram 哈希向量（numpy 实现），
  检索流程、向量库结构、余弦排序与教材完全一致，只是向量来源不同。

运行：uv run python local_search.py
"""

import hashlib
import os

import numpy as np
from numpy import dot
from numpy.linalg import norm

from config import EMBEDDING_MODEL, LOCAL_DOCS_DIR, client

# 本地哈希向量维度
LOCAL_VECTOR_DIM = 512


# ---------------------------------------------------------------------------
# 文档读取
# ---------------------------------------------------------------------------
def load_local_docs(path: str | os.PathLike = LOCAL_DOCS_DIR) -> list[dict]:
    """读取目录下全部文本文件，返回 [{"file_name": ..., "content": ...}]。"""
    docs = []
    for file_name in os.listdir(path):
        file_path = os.path.join(path, file_name)
        if not os.path.isfile(file_path):
            continue
        with open(file_path, "r", encoding="utf-8") as f:
            content = f.read()
        docs.append(
            {
                "file_name": file_name,
                "content": content,
            }
        )
    return docs


# ---------------------------------------------------------------------------
# 关键词检索
# ---------------------------------------------------------------------------
def keyword_search(query: str, documents: list[dict]) -> list[dict]:
    results = []
    for doc in documents:
        if query in doc["content"]:
            results.append(doc)
    return results


# ---------------------------------------------------------------------------
# 向量化：优先在线 Embedding，否则本地字符 n-gram 哈希向量
# ---------------------------------------------------------------------------
def _local_embed(text: str) -> list[float]:
    """中文友好的轻量本地向量：单字 + 相邻二元组 哈希到固定维度并 L2 归一化。"""
    vector = np.zeros(LOCAL_VECTOR_DIM, dtype=np.float64)

    chars = list(text.lower())
    tokens = list(chars)
    tokens.extend(text[i : i + 2] for i in range(len(text) - 1))

    for token in tokens:
        digest = hashlib.md5(token.encode("utf-8")).hexdigest()
        index = int(digest, 16) % LOCAL_VECTOR_DIM
        vector[index] += 1.0

    length = norm(vector)
    if length > 0:
        vector = vector / length
    return vector.tolist()


def build_embedding(text: str) -> list[float]:
    """把文本转换成向量。

    配置了 EMBEDDING_MODEL 时调用 OpenAI 兼容 Embeddings 接口；
    否则使用本地哈希向量，保证离线可运行。
    """
    if EMBEDDING_MODEL:
        response = client.embeddings.create(
            model=EMBEDDING_MODEL,
            input=text,
        )
        return response.data[0].embedding

    return _local_embed(text)


# ---------------------------------------------------------------------------
# 余弦相似度检索
# ---------------------------------------------------------------------------
def cosine_similarity(a, b) -> float:
    return dot(a, b) / (norm(a) * norm(b))


def vector_search(query: str, vector_store: list[dict]) -> list[dict]:
    query_vector = build_embedding(query)

    scores = []
    for item in vector_store:
        score = cosine_similarity(query_vector, item["vector"])
        scores.append(
            {
                "file_name": item["file_name"],
                "score": score,
                "content": item["content"],
            }
        )

    scores.sort(key=lambda x: x["score"], reverse=True)
    return scores


if __name__ == "__main__":
    # 1) 读取本地文档
    documents = load_local_docs()
    print("【1】读取本地文档 load_local_docs：")
    for doc in documents:
        print(f"  - {doc['file_name']}: {doc['content'].strip()}")

    # 2) 关键词检索
    print("\n【2】关键词检索 keyword_search('知识管理')：")
    for item in keyword_search("知识管理", documents):
        print(f"  -> {item['file_name']}: {item['content'].strip()}")

    # 3) 构建本地知识向量库
    print("\n【3】构建向量库 vector_store ...")
    vector_store = []
    for doc in documents:
        vector = build_embedding(doc["content"])
        vector_store.append(
            {
                "file_name": doc["file_name"],
                "content": doc["content"],
                "vector": vector,
            }
        )
    vector_source = EMBEDDING_MODEL or f"本地哈希向量(dim={LOCAL_VECTOR_DIM})"
    print(f"向量构建完成，向量来源：{vector_source}，文档数：{len(vector_store)}")

    # 4) 用户问题向量化 + 向量检索
    query = "自主智能体如何用于企业知识管理"
    print(f"\n【4】向量检索 query：{query}")
    results = vector_search(query, vector_store)
    for rank, item in enumerate(results, start=1):
        print(
            f"  {rank}. {item['file_name']} "
            f"score={item['score']:.3f}\n"
            f"     {item['content'].strip()}"
        )
