"""The agent as a LangGraph graph.

    write_sql -> check_sql -> run_sql -> write_answer
        ^            |           |
        +---- error message -----+      (at most MAX_ATTEMPTS drafts)

Each function below is one node. It receives the state and returns the fields it changed.
"""
from __future__ import annotations

import json
import os
from typing import TypedDict

import psycopg
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field

from agent.db import run_query
from agent.prompts import ANSWER_PROMPT, sql_system_prompt
from agent.sql_guard import UnsafeSQL, check_sql

MAX_ATTEMPTS = 3
DEFAULT_MODEL = "gemini-3.5-flash-lite"


class SQLDraft(BaseModel):
    """What the model must return in the write_sql step."""
    answerable: bool = Field(description="false if the data cannot answer the question")
    sql: str = Field(default="", description="one PostgreSQL SELECT statement, empty if not answerable")
    reason: str = Field(default="", description="why it is not answerable, in the language of the question")


class State(TypedDict, total=False):
    question: str
    attempts: int
    sql: str
    error: str | None      # last problem; sent back to the model on the next attempt
    result: dict | None    # {"columns", "rows", "truncated"}
    answer: str
    tokens: int


def _tokens(message) -> int:
    return (getattr(message, "usage_metadata", None) or {}).get("total_tokens", 0)


def found_nothing(result: dict) -> bool:
    """No rows, or one row of only 0 and NULL, which is what count(*) and median return when no LCA matches."""
    rows = result["rows"]
    return not rows or (len(rows) == 1 and all(value in (0, None) for value in rows[0]))


def build_graph(llm, system_prompt=sql_system_prompt, run=run_query, with_answer=True):
    """llm and run are parameters so the tests can pass in fakes.
    with_answer=False stops after the query; scoring only needs the result table."""
    writer = llm.with_structured_output(SQLDraft, include_raw=True)

    def write_sql(state: State) -> State:
        messages = [("system", system_prompt()), ("human", state["question"])]
        if state.get("error"):
            messages.append(("human", f"Your previous SQL:\n{state.get('sql', '')}\n\nProblem:\n{state['error']}\n\n"
                                      "Write a corrected query."))
        reply = writer.invoke(messages)
        draft, used = reply["parsed"], _tokens(reply["raw"])
        update: State = {"attempts": state.get("attempts", 0) + 1, "tokens": state.get("tokens", 0) + used}
        if draft is None:
            return {**update, "sql": "", "error": "The reply did not match the required format."}
        if not draft.answerable:
            return {**update, "sql": "", "error": None, "answer": draft.reason or "The data cannot answer this."}
        return {**update, "sql": draft.sql, "error": None}

    def check(state: State) -> State:
        try:
            return {"sql": check_sql(state["sql"]), "error": None}
        except UnsafeSQL as e:
            return {"error": str(e)}

    def run_sql(state: State) -> State:
        try:
            result = run(state["sql"])
        except psycopg.OperationalError as e:
            if not isinstance(e, psycopg.errors.QueryCanceled):
                raise  # the database is down: a new query will not help
            return {"error": "The query took too long. Filter by fiscal_year or simplify it."}
        except psycopg.Error as e:
            return {"error": str(e).strip()}
        if found_nothing(result) and state["attempts"] == 1:
            return {"result": result, "error": "The query matched no LCAs. Check the spelling of names, cities, codes "
                                               "and other filter values. If the query is right, send it again."}
        return {"result": result, "error": None}

    def write_answer(state: State) -> State:
        if state.get("error"):
            return {"answer": f"Sorry, I could not build a working query after {state['attempts']} attempts. "
                              f"Last problem: {state['error']}"}
        result = {**state["result"], "rows": state["result"]["rows"][:50]}
        reply = llm.invoke([
            ("system", ANSWER_PROMPT),
            ("human", f"Question: {state['question']}\n\nSQL: {state['sql']}\n\n"
                      f"Result: {json.dumps(result, ensure_ascii=False)}"),
        ])
        return {"answer": reply.text.strip(), "tokens": state["tokens"] + _tokens(reply)}

    def after_write(state: State) -> str:
        if state.get("answer"):
            return END                       # not answerable: the reason is the answer
        return retry_or_give_up(state) if state["error"] else "check_sql"

    def retry_or_give_up(state: State) -> str:
        return "write_sql" if state["attempts"] < MAX_ATTEMPTS else "write_answer"

    def after_check(state: State) -> str:
        return retry_or_give_up(state) if state["error"] else "run_sql"

    def after_run(state: State) -> str:
        if state["error"]:
            return retry_or_give_up(state)
        return "write_answer" if with_answer else END

    graph = StateGraph(State)
    graph.add_node("write_sql", write_sql)
    graph.add_node("check_sql", check)
    graph.add_node("run_sql", run_sql)
    graph.add_node("write_answer", write_answer)
    graph.add_edge(START, "write_sql")
    graph.add_conditional_edges("write_sql", after_write, ["write_sql", "check_sql", "write_answer", END])
    graph.add_conditional_edges("check_sql", after_check, ["write_sql", "run_sql", "write_answer"])
    graph.add_conditional_edges("run_sql", after_run, ["write_sql", "write_answer", END])
    graph.add_edge("write_answer", END)
    return graph.compile()


def make_llm():
    from langchain_google_genai import ChatGoogleGenerativeAI

    if not os.environ.get("GOOGLE_API_KEY"):
        raise RuntimeError("GOOGLE_API_KEY is not set. Add it to .env.")
    options = {"base_url": os.environ["GEMINI_BASE_URL"]} if os.environ.get("GEMINI_BASE_URL") else {}
    return ChatGoogleGenerativeAI(model=os.environ.get("AGENT_MODEL") or DEFAULT_MODEL,
                                  timeout=60, max_retries=3, **options)


def ask(question: str) -> State:
    return build_graph(make_llm()).invoke({"question": question})
