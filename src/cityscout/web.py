"""The map page: uv run python -m cityscout.web  ->  http://127.0.0.1:8000"""
from pathlib import Path

import psycopg
from fastapi import FastAPI
from fastapi.responses import FileResponse
from google.genai import errors
from pydantic import BaseModel

from . import agent, embed, llm
from .trace import lf

# A turn must fit the function's time limit (vercel.json): retry busy APIs twice (5 s + 10 s), not 5 times.
llm.RETRIES = embed.RETRIES = 2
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
    try:
        try:
            r = agent.ask(body.thread_id, body.message)
        except psycopg.OperationalError:   # serverless: the cached connection went stale while idle
            agent._graph.cache_clear()
            r = agent.ask(body.thread_id, body.message)
    except llm.QuotaExhausted:
        return {"answer": "The free daily Gemini quota is used up. Try again tomorrow.", "places": []}
    except errors.APIError as e:
        if e.code != 429 and (e.code or 0) < 500:
            raise
        return {"answer": "Gemini is busy right now (too many requests). Try again in a minute.", "places": []}
    lf().flush()
    out = {"answer": r["answer"], "places": r["places"]}
    if r.get("question"):
        out["question"], out["options"] = r["question"], r["options"]
    return out


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8000)
