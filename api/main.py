"""HTTP API around the agent. It also serves the web page.

    make web      build the page once (needs Node.js)
    make api      then open http://localhost:8000 (the page) or http://localhost:8000/docs (the API)
"""
from __future__ import annotations

import logging
import time
from contextlib import asynccontextmanager
from pathlib import Path

import psycopg
from fastapi import FastAPI, HTTPException, Request
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from agent.db import run_query
from agent.graph import build_graph, make_llm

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


def create_app(graph=None, web_dist: Path = WEB_DIST) -> FastAPI:
    """The tests pass in a fake graph. Otherwise the real one is built once, at startup."""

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
        started = time.monotonic()
        try:
            state = request.app.state.graph.invoke({"question": body.question})
        except psycopg.OperationalError as e:
            log.error("database error: %s", e)
            raise HTTPException(503, "The database is not reachable.") from None
        except Exception:  # wrong key, no quota, network. Details go to the log, never to the visitor.
            log.exception("agent error")
            raise HTTPException(502, "The AI model did not answer. Please try again.") from None
        result = None if state.get("error") else state.get("result")
        return Answer(
            answer=state["answer"],
            sql=state.get("sql", ""),
            columns=result["columns"] if result else [],
            rows=result["rows"] if result else [],
            truncated=result["truncated"] if result else False,
            attempts=state["attempts"],
            seconds=round(time.monotonic() - started, 1),
        )

    # Last, so that /api/... and /docs win over files. Page and API share one address: no CORS setup needed.
    if web_dist.is_dir():
        app.mount("/", StaticFiles(directory=web_dist, html=True), name="web")
    else:
        log.warning("The web page is not built yet. Run 'make web'.")

    return app


app = create_app()
