"""The map page: uv run python -m cityscout.web  ->  http://127.0.0.1:8000"""
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from pydantic import BaseModel

from . import agent
from .trace import lf

app = FastAPI()
INDEX = Path(__file__).with_name("static") / "index.html"


class AskIn(BaseModel):
    thread_id: str
    message: str


@app.get("/")
def index():
    return FileResponse(INDEX)


@app.post("/ask")
def ask(body: AskIn):
    r = agent.ask(body.thread_id, body.message)
    lf().flush()
    out = {"answer": r["answer"], "places": r["places"]}
    if r.get("question"):
        out["question"], out["options"] = r["question"], r["options"]
    return out


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8000)
