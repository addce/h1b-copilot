"""The graph is tested with a fake model and a fake database: no API key, no cost, no Docker."""
import psycopg
from langchain_core.messages import AIMessage

from agent.graph import MAX_ATTEMPTS, SQLDraft, build_graph

GOOD = "SELECT count(*) AS n FROM h1b_filings"
ROWS = {"columns": ["n"], "rows": [[42]], "truncated": False}


class FakeLLM:
    """Returns the prepared drafts one by one and remembers what it was asked."""

    def __init__(self, *drafts):
        self.drafts, self.prompts = list(drafts), []

    def with_structured_output(self, schema, include_raw):
        return self

    def invoke(self, messages):
        self.prompts.append(messages)
        if "Result:" in messages[-1][1]:
            return AIMessage(content="There were 42.")
        return {"parsed": self.drafts.pop(0), "raw": AIMessage(content="")}


def ask(llm, run=lambda sql: ROWS):
    return build_graph(llm, system_prompt=lambda: "system", run=run).invoke({"question": "How many?"})


def test_happy_path():
    state = ask(FakeLLM(SQLDraft(answerable=True, sql=GOOD)))
    assert state["answer"] == "There were 42."
    assert state["attempts"] == 1


def test_unsafe_sql_never_reaches_the_database():
    seen = []
    llm = FakeLLM(SQLDraft(answerable=True, sql="DROP TABLE lca_cases"), SQLDraft(answerable=True, sql=GOOD))
    state = ask(llm, run=lambda sql: seen.append(sql) or ROWS)
    assert seen == [GOOD]
    assert state["attempts"] == 2


def test_database_error_is_sent_back_to_the_model():
    def run(sql):
        if "wage" in sql:
            raise psycopg.errors.UndefinedColumn('column "wage" does not exist')
        return ROWS

    llm = FakeLLM(SQLDraft(answerable=True, sql="SELECT wage FROM h1b_filings"), SQLDraft(answerable=True, sql=GOOD))
    state = ask(llm, run)
    assert state["answer"] == "There were 42."
    assert 'column "wage" does not exist' in llm.prompts[1][-1][1]


def test_gives_up_after_max_attempts():
    llm = FakeLLM(*[SQLDraft(answerable=True, sql="DROP TABLE lca_cases")] * 10)
    state = ask(llm)
    assert state["attempts"] == MAX_ATTEMPTS
    assert "could not build a working query" in state["answer"]


def test_unanswerable_question_stops_early():
    state = ask(FakeLLM(SQLDraft(answerable=False, reason="The data has no lottery results.")))
    assert state["answer"] == "The data has no lottery results."
    assert "result" not in state


def test_empty_result_is_checked_once_then_accepted():
    empty = {"columns": ["n"], "rows": [], "truncated": False}
    state = ask(FakeLLM(*[SQLDraft(answerable=True, sql=GOOD)] * 3), run=lambda sql: empty)
    assert state["attempts"] == 2
    assert not state["error"]


def test_known_companies_come_from_the_alias_file():
    from agent.prompts import known_companies

    names = known_companies()
    assert "Amazon" in names and "JPMorgan Chase" in names
    assert all("match wins" not in n for n in names)  # the comment lines in the CSV are skipped
