"""HTTP API around the agent. It also serves the web page.

    make web      build the page once (needs Node.js)
    make api      then open http://localhost:8000 (the page) or http://localhost:8000/docs (the API)
"""
from __future__ import annotations

import logging
import os
import time
from contextlib import asynccontextmanager
from pathlib import Path

import psycopg
from fastapi import FastAPI, HTTPException, Request
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from agent.db import run_query
from agent.graph import build_graph, make_llm
from api.limits import Cache, Limiter

log = logging.getLogger("uvicorn.error")
WEB_DIST = Path(__file__).resolve().parent.parent / "web" / "dist"


class Question(BaseModel):
    question: str = Field(min_length=3, max_length=500,
                          examples=["Which 10 companies filed the most entry-level software engineer LCAs in FY2026?"])


class Answer(BaseModel):
    answer: str
    sql: str = Field(description="empty if the data cannot answer the question")
    columns: list[str]
    rows: list[list]
    truncated: bool = Field(description="true if only the first rows are returned")
    attempts: int = Field(description="how many SQL drafts the model needed")
    seconds: float


def visitor(request: Request) -> str:
    """The visitor's IP address. Cloud Run adds it as the last entry of X-Forwarded-For;
    earlier entries come from the visitor and can be faked."""
    forwarded = request.headers.get("x-forwarded-for")
    return forwarded.split(",")[-1].strip() if forwarded else request.client.host


def create_app(graph=None, web_dist: Path = WEB_DIST, limiter: Limiter | None = None) -> FastAPI:
    """The tests pass in a fake graph. Otherwise the real one is built once, at startup."""
    # scripts/deploy.sh sets the limits for the public website. On your own computer there are none.
    limiter = limiter or Limiter(per_hour=int(os.environ.get("ASK_LIMIT_PER_HOUR", 0)),
                                 per_day=int(os.environ.get("ASK_LIMIT_PER_DAY", 0)))
    cache = Cache()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.graph = graph or build_graph(make_llm())
        yield

    app = FastAPI(title="H-1B Job Copilot", lifespan=lifespan)

    @app.get("/api/health")
    def health() -> dict:
        """Is the server up, and can it reach the database?"""
        try:
            run_query("SELECT 1")
        except psycopg.Error as e:
            log.warning("health check failed: %s", e)
            raise HTTPException(503, "The database is not reachable.") from None
        return {"status": "ok"}

    # A plain "def": FastAPI runs it in a worker thread, so one slow question does not block the others.
    @app.post("/api/ask")
    def ask(body: Question, request: Request) -> Answer:
        if known := cache.get(body.question):
            return known
        if reason := limiter.refuse(visitor(request)):
            raise HTTPException(429, reason)
        started = time.monotonic()
        try:
            state = request.app.state.graph.invoke({"question": body.question})
        except psycopg.OperationalError as e:
            log.error("database error: %s", e)
            raise HTTPException(503, "The database is not reachable.") from None
        except Exception as e:  # wrong key, no quota, network. Details go to the log, never to the visitor.
            log.exception("agent error")
            if "RESOURCE_EXHAUSTED" in str(e):
                raise HTTPException(503, "The AI model has reached its usage limit. Try again in a few minutes.") from None
            raise HTTPException(502, "The AI model did not answer. Please try again.") from None
        result = None if state.get("error") else state.get("result")
        answer = Answer(
            answer=state["answer"],
            sql=state.get("sql", ""),
            columns=result["columns"] if result else [],
            rows=result["rows"] if result else [],
            truncated=result["truncated"] if result else False,
            attempts=state["attempts"],
            seconds=round(time.monotonic() - started, 1),
        )
        log.info("question=%r attempts=%d seconds=%.1f rows=%d", body.question, answer.attempts, answer.seconds,
                 len(answer.rows))
        if not state.get("error"):
            cache.put(body.question, answer)
        return answer

    # Last, so that /api/... and /docs win over files. Page and API share one address: no CORS setup needed.
    if web_dist.is_dir():
        app.mount("/", StaticFiles(directory=web_dist, html=True), name="web")
    else:
        log.warning("The web page is not built yet. Run 'make web'.")

    return app


app = create_app()
