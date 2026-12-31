"""多智能体自主调研系统 —— Web 服务入口。

提供：
- GET  /                单页 UI（static/index.html）
- GET  /api/health      健康检查（Docker healthcheck 使用）
- POST /api/research    执行调研流水线，SSE 实时推送各阶段事件

本地运行：
    uv run uvicorn server:app --reload --port 8000
Docker：
    docker compose up -d --build
"""

import json
import queue
import threading
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from config import MODEL_NAME
from pipeline import run_research_pipeline

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"

app = FastAPI(title="多智能体自主调研系统", version="1.0.0")
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

SENTINEL = object()


class ResearchRequest(BaseModel):
    user_input: str = Field(..., min_length=1, description="调研任务描述")
    chapter_limit: int = Field(default=4, ge=1, le=4, description="生成章节数（1-4）")


@app.get("/")
def index():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/health")
def health():
    return {"status": "ok", "model": MODEL_NAME}


def _sse(event: dict) -> str:
    return f"data: {json.dumps(event, ensure_ascii=False)}\n\n"


@app.post("/api/research")
def research(req: ResearchRequest):
    """SSE 流式接口：在后台线程执行同步流水线，事件经队列实时转发给浏览器。"""
    event_queue: queue.Queue = queue.Queue()

    def worker() -> None:
        try:
            result = run_research_pipeline(
                req.user_input,
                cb=event_queue.put,
                chapter_limit=req.chapter_limit,
            )
            # 完成事件只带统计信息，完整内容已经通过前面的事件增量推给前端
            mode = result.get("mode", {})
            event_queue.put(
                {
                    "type": "done",
                    "stats": {
                        "chapters": len(result["sections"]),
                        "materials": len(result["materials"]),
                        "report_chars": len(result["final_report"]),
                        "web_sources": mode.get("web_count", 0),
                        "knowledge_mode": mode.get("knowledge_mode", False),
                    },
                }
            )
        except Exception as e:  # noqa: BLE001 - 任何异常都要通过 SSE 告知前端
            event_queue.put(
                {"type": "error", "message": f"{type(e).__name__}: {e}"}
            )
        finally:
            event_queue.put(SENTINEL)

    thread = threading.Thread(target=worker, daemon=True)
    thread.start()

    def event_stream():
        while True:
            item = event_queue.get()
            if item is SENTINEL:
                break
            yield _sse(item)

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",  # 禁止反向代理缓冲，保证 SSE 实时
        },
    )


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("server:app", host="127.0.0.1", port=8000, reload=False)
