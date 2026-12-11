"""SSE教学服务：合成字符，内存计数，禁止用于真实业务。"""
import asyncio
from typing import Literal
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

class Input(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", str_strip_whitespace=True)
    request_id: str = Field(pattern=r"^demo-[0-9]{3}$")
    text: str = Field(min_length=1, max_length=40)
    mode: Literal["normal", "error", "truncated"] = "normal"

class Event(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    request_id: str
    seq: int = Field(ge=1)
    kind: Literal["delta", "done", "error"]
    text: str = ""
    code: str = ""

def frame(e: Event) -> bytes:
    # StreamingResponse不替你校验每帧，显式构建Event再序列化。
    return (f"id: {e.request_id}:{e.seq}\nevent: {e.kind}\n"
            f"data: {e.model_dump_json()}\n\n").encode("utf-8")

app = FastAPI()
app.state.closed = 0

@app.get("/health")
def health():
    return {"status": "ok", "closed_streams": app.state.closed}

@app.post("/v1/stream")
async def stream(body: Input, request: Request):
    if request.headers.get("last-event-id") is not None:
        raise HTTPException(409, "Replay is not supported by this demo")
    async def produce():
        try:
            for seq, char in enumerate(body.text, 1):
                if await request.is_disconnected():
                    return
                yield b": heartbeat\n\n"
                await asyncio.sleep(0.05)  # 合成I/O，非模型时延。
                yield frame(Event(request_id=body.request_id, seq=seq,
                                  kind="delta", text=char))
                if body.mode == "error":
                    yield frame(Event(request_id=body.request_id, seq=seq+1,
                                      kind="error", code="DEMO_FAILURE"))
                    return
                if body.mode == "truncated":
                    return  # HTTP正常结束，但缺少业务终帧。
            yield frame(Event(request_id=body.request_id, seq=len(body.text)+1,
                              kind="done", text=body.text))
        finally:
            app.state.closed += 1  # 只证明本fixture生成器退出。
    return StreamingResponse(produce(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache",
                                      "X-Accel-Buffering": "no"})
