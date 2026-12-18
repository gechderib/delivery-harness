"""The mold is read by a second model against the conversation, and the analyst corrects what it can point to."""
import types

from harness.factory import stages

QA = [{"key": "limit", "persona": "tomas", "question": "What is the approval limit?", "answer": "Above $250. Exactly $250 does not."}]


class Models:
    workdir = "workdir"

    def __init__(self, answers):
        self.answers, self.calls = list(answers), []

    async def chat(self, messages, agent="", **kw):
        self.calls.append((agent, messages[1]["content"]))
        out = self.answers.pop(0)
        return types.SimpleNamespace(json=lambda: out, text="{}")


async def test_the_reviewer_reports_only_points_with_evidence():
    m = Models([{"problems": [{"where": "approval_limit", "problem": "mold says 200, Tomas said 250", "evidence": "limit"},
                              {"where": "R3", "problem": "I would word this differently"},          # no evidence
                              "not an object"]}])
    got = await stages.review_mold(m, {"rules": [{"id": "R1", "text": "x"}], "params": {"approval_limit": {"value": 20000}}},
                                   "order text", "brief", QA)
    assert [p["where"] for p in got] == ["approval_limit"]
    agent, prompt = m.calls[0]
    assert agent == "referee" and "Exactly $250 does not." in prompt and "approval_limit" in prompt   # a different model from the analyst


async def test_the_analyst_gets_its_first_mold_and_the_reviewers_points_for_the_second_pass():
    first = {"rules": [{"id": "R1", "text": "limit 200"}]}
    m = Models([{"rules": [{"id": "R1", "text": "limit 250"}]}])
    out = await stages.write_mold(m, "order text", "brief", QA, [], [], first,
                                  [{"where": "R1", "problem": "limit is 250", "evidence": "limit"}])
    agent, prompt = m.calls[0]
    assert agent == "analyst" and "YOUR FIRST MOLD" in prompt and "limit is 250" in prompt and "same rule ids" in prompt
    assert out["rules"][0]["text"] == "limit 250"
