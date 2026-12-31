# 多智能体自主调研系统 —— 一键部署镜像
FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# 先单独安装依赖，利用 Docker 层缓存（代码变更不会重装依赖）
COPY requirements.txt .
RUN pip install --index-url https://pypi.tuna.tsinghua.edu.cn/simple -r requirements.txt

# 复制项目代码（.env 由 .dockerignore 排除，运行时通过 env_file 注入）
COPY . .

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=6s --start-period=12s --retries=3 \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=5).status == 200 else 1)"

CMD ["uvicorn", "server:app", "--host", "0.0.0.0", "--port", "8000"]
