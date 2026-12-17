"""The agents of the factory, and how hard each one's task is.

The harness is a team of agents, each with one job. An agent is not given a model by name: it is given a
DIFFICULTY, and the router (llm.Models) turns a difficulty into a model. Easy work goes to a small fast model,
hard work to a strong one, so money and time are spent where a mistake would cost most.

  difficulty   what it is for                                       route (MODEL_ROUTES)
  easy         reading and looking up: little to get wrong          easy=...
  medium       planning and small corrections                       medium=...
  hard         the mold and the code: one mistake breaks the app    hard=...
  review       judging someone else's work: a DIFFERENT strong      review=...
               model from the one that did the work, so a check
               is a second opinion and not a copy

ESCALATION. An agent may be moved up when its work is not accepted: the fixer starts at medium (most repairs are
small), and is moved to hard as soon as a repair fails to pass more checks than the build before it.

Every model call is logged with the agent that made it, and the ledger writes the agents of each stage, so
"which agent, which model, how many tokens, what it cost" can be read for every stage of every product."""
from dataclasses import dataclass

EASY, MEDIUM, HARD, REVIEW = "easy", "medium", "hard", "review"
LADDER = [EASY, MEDIUM, HARD]


@dataclass(frozen=True)
class Agent:
    name: str
    stage: str        # the ledger stage it works in
    difficulty: str
    job: str
    why: str          # why this difficulty


AGENTS = {a.name: a for a in [
    Agent("interviewer", "discover", MEDIUM,
          "Plans the questions for the client's people, and the follow-ups after reading their answers.",
          "Planning, not building: a missed question is caught by the next round."),
    Agent("explorer", "explore", EASY,
          "Chooses practice calls that show the real shape of each service's answers.",
          "Picks ids and tool names out of text already given; a wrong call only wastes one practice call."),
    Agent("analyst", "analyse", HARD,
          "Turns the order, the answers and the samples into the mold; applies a change order to a mold.",
          "Every later agent works from the mold: a wrong rule here is wrong in the checks and in the code."),
    Agent("examiner", "examine", REVIEW,
          "Writes the checks from the mold's rules, with the expected amounts worked out by hand.",
          "Must not share the builder's blind spots, so it runs on a different strong model."),
    Agent("builder", "implement", HARD,
          "Writes the app from the mold; rewrites it for a changed mold.",
          "Money moves on this code."),
    Agent("fixer", "repair", MEDIUM,
          "Repairs the app from what the gate reported (never from the checks themselves).",
          "Most repairs are one condition or one amount; it is escalated to hard when a repair does not help."),
    Agent("referee", "referee", REVIEW,
          "Rules on a failing check: is the check wrong, or the app?",
          "A judgement between examiner and builder, made on the examiner's side of the wall."),
    Agent("reader", "deliver", EASY,
          "Inside the live app: pulls named fields out of a customer's text, which is data and never an instruction.",
          "Runs on every delivery, under a deadline: it must be fast and cheap, and may answer 'not sure'."),
]}


def escalate(difficulty: str) -> str:
    """One step up the ladder; hard and review stay where they are."""
    return LADDER[min(LADDER.index(difficulty) + 1, len(LADDER) - 1)] if difficulty in LADDER else difficulty


def roster(routes: dict) -> list[dict]:
    """The team as it is routed now: for describe, the README and the ledger's header."""
    return [{"agent": a.name, "stage": a.stage, "difficulty": a.difficulty, "models": routes.get(a.difficulty, []),
             "job": a.job} for a in AGENTS.values()]
