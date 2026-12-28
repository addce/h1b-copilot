"""The API is tested with a fake agent: no API key, no database."""
import psycopg
import pytest
from fastapi.testclient import TestClient

from api.main import create_app

STATE = {"answer": "Amazon filed the most.", "sql": "SELECT company FROM h1b_filings", "error": None, "attempts": 1,
         "result": {"columns": ["company", "lca_count"], "rows": [["Amazon", 5]], "truncated": False}}


class FakeGraph:
    def __init__(self, state=None, raises=None):
        self.state, self.raises, self.asked = state, raises, []

    def invoke(self, state):
        self.asked.append(state["question"])
        if self.raises:
            raise self.raises
        return self.state


def post(graph, question="Who files the most LCAs?"):
    with TestClient(create_app(graph)) as client:
        return client.post("/api/ask", json={"question": question})


def test_answer_with_table():
    body = post(FakeGraph(STATE)).json()
    assert body["answer"] == "Amazon filed the most."
    assert body["rows"] == [["Amazon", 5]]
    assert body["sql"].startswith("SELECT")


def test_refusal_has_no_table():
    response = post(FakeGraph({"answer": "No lottery data.", "sql": "", "error": None, "attempts": 1}))
    assert response.status_code == 200
    assert response.json()["columns"] == [] and response.json()["sql"] == ""


@pytest.mark.parametrize("question", ["", "hi", "x" * 501])
def test_bad_questions_never_reach_the_model(question):
    graph = FakeGraph(STATE)
    assert post(graph, question).status_code == 422
    assert graph.asked == []


def test_errors_do_not_leak_details():
    response = post(FakeGraph(raises=RuntimeError("API key AIza-secret is invalid")))
    assert response.status_code == 502
    assert "secret" not in response.text


def test_database_down_is_503():
    assert post(FakeGraph(raises=psycopg.OperationalError("connection refused"))).status_code == 503


def test_page_is_served_next_to_the_api(tmp_path):
    (tmp_path / "index.html").write_text("<title>H-1B Job Copilot</title>")
    with TestClient(create_app(FakeGraph(STATE), web_dist=tmp_path)) as client:
        assert "H-1B Job Copilot" in client.get("/").text
        assert client.post("/api/ask", json={"question": "Who files most?"}).status_code == 200


def test_api_works_before_the_page_is_built(tmp_path):
    with TestClient(create_app(FakeGraph(STATE), web_dist=tmp_path / "missing")) as client:
        assert client.get("/").status_code == 404
        assert client.get("/docs").status_code == 200
