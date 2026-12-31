"""第 12 章公共配置。

从项目根目录的 .env 读取 DeepSeek 配置（OpenAI 兼容协议），
全章模块统一复用同一个 client 与路径常量。
"""

import os
from pathlib import Path

from dotenv import load_dotenv
from openai import OpenAI

# 项目根目录（本文件所在目录），保证从任意工作目录运行都能找到 .env / local_docs
BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

API_KEY = os.getenv("OPENAI_API_KEY")
BASE_URL = os.getenv("OPENAI_BASE_URL", "https://api.deepseek.com")
MODEL_NAME = os.getenv("OPENAI_MODEL", "deepseek-chat")

# DeepSeek 不提供 Embeddings 接口：
# 在 .env 中配置 EMBEDDING_MODEL（如其他兼容服务商）后走在线向量，否则走本地向量
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "").strip() or None

# 12.2.3 预留的搜索后端地址
SEARCH_SERVICE_URL = os.getenv(
    "SEARCH_SERVICE_URL", "http://search-service/search"
)

LOCAL_DOCS_DIR = BASE_DIR / "local_docs"

if not API_KEY:
    raise ValueError("未检测到 OPENAI_API_KEY，请检查项目根目录下的 .env 文件")

client = OpenAI(api_key=API_KEY, base_url=BASE_URL)
