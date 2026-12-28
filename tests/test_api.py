"""The API is tested with a fake agent: no API key, no database."""
import psycopg
import pytest
from fastapi.testclient import TestClient

from api.limits import Limiter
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


def test_repeated_question_is_answered_from_memory():
    graph = FakeGraph(STATE)
    with TestClient(create_app(graph, limiter=Limiter(per_hour=1))) as client:
        for question in ("Who files most?", "  who files MOST"):
            assert client.post("/api/ask", json={"question": question}).status_code == 200
    assert graph.asked == ["Who files most?"]


def test_failed_answers_are_not_remembered():
    graph = FakeGraph({**STATE, "error": "timeout", "answer": "Sorry"})
    with TestClient(create_app(graph)) as client:
        for _ in range(2):
            client.post("/api/ask", json={"question": "Who files most?"})
    assert len(graph.asked) == 2


def test_each_visitor_has_a_limit():
    graph = FakeGraph(STATE)
    with TestClient(create_app(graph, limiter=Limiter(per_hour=2))) as client:
        def status(number, forwarded):
            return client.post("/api/ask", json={"question": f"Question {number}"},
                               headers={"X-Forwarded-For": forwarded}).status_code
        assert [status(i, f"9.9.9.{i}, 1.1.1.1") for i in range(3)] == [200, 200, 429]  # a faked address does not help
        assert status(4, "2.2.2.2") == 200


def test_limits_reset_with_time():
    now = [0]
    limiter = Limiter(per_hour=1, per_day=2, clock=lambda: now[0])
    assert limiter.refuse("a") is None
    assert "per hour" in limiter.refuse("a")
    assert limiter.refuse("b") is None
    assert "for today" in limiter.refuse("c")
    now[0] = 24 * 3600
    assert limiter.refuse("a") is None


def test_model_quota_has_its_own_message():
    response = post(FakeGraph(raises=RuntimeError("429 RESOURCE_EXHAUSTED secret")))
    assert response.status_code == 503
    assert "usage limit" in response.text and "secret" not in response.text
