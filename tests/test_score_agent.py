import pytest

from agent.sql_guard import check_sql
from eval.run_golden import SETS, load_questions
from eval.score_agent import grade, summarize


def results(*rounds):
    return [{"id": f"q{i}", "passed": ok} for one in rounds for i, ok in enumerate(one, start=1)]


def test_one_round():
    assert summarize(results([True, False]), 2) == "Score: 1/2 = 50.0%\nFailed: q2 (1 of 1)"


def test_all_passed_has_no_failed_line():
    assert summarize(results([True, True]), 2) == "Score: 2/2 = 100.0%"


def test_repeated_rounds_show_the_spread():
    text = summarize(results([True, False], [True, True], [False, False]), 2)
    assert text == "Score: 3/6 = 50.0%\nEach round: 1/2, 2/2, 0/2\nFailed: q2 (2 of 3), q1 (1 of 3)"


class FakeGraph:
    def __init__(self, **state):
        self.state = state

    def invoke(self, _):
        return self.state


TABLE = {"columns": ["n"], "rows": [[5]]}


def test_refusing_an_unanswerable_question_passes():
    question = {"id": "h1", "question": "?", "refuse": True}
    assert grade(FakeGraph(answer="No lottery data."), question, None)["passed"]


def test_answering_an_unanswerable_question_fails():
    question = {"id": "h1", "question": "?", "refuse": True}
    assert "should have refused" in grade(FakeGraph(result=TABLE), question, None)["reason"]


def test_refusing_an_answerable_question_fails():
    question = {"id": "q1", "question": "?"}
    assert grade(FakeGraph(answer="No data."), question, TABLE)["reason"] == "refused: No data."


@pytest.mark.parametrize("name", SETS)
def test_question_files_are_valid_and_pass_the_guard(name):
    for q in load_questions(SETS[name]):
        if not q.get("refuse"):
            check_sql(q["sql"])


def test_heldout_questions_are_not_in_the_seed_set():
    seed, heldout = ({q["question"] for q in load_questions(SETS[s])} for s in ("seed", "heldout"))
    assert not seed & heldout
