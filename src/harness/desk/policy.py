"""Policy values as versioned config. The rules (R1-R12) live in engine.py; the NUMBERS live here, so a policy
change is a new version of this config, not a code change. Source of v1: the Week 2 brief and the people's answers.
Source of v2: the holiday change order. Amounts are US cents."""
from dataclasses import asdict, dataclass, replace
from datetime import date, datetime
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")  # the shop runs on US Eastern time


def local_date(virtual_now: str) -> date:
    """The shop's calendar date for a virtual_now. Never the machine's clock."""
    dt = datetime.fromisoformat(virtual_now)
    return dt.date() if dt.tzinfo is None else dt.astimezone(ET).date()


def half_up_div(n: int, d: int) -> int:
    return (2 * n + d) // (2 * d)


def pct(amount: int, p: int) -> int:
    """p percent of amount, rounded half up to the cent."""
    return half_up_div(amount * p, 100)


def money(cents: int) -> str:
    return f"${cents / 100:,.2f}"


@dataclass(frozen=True)
class Policy:
    version: int
    window_days: int = 30                       # R1: day 0 = delivery day; day 30 is inside
    late_days: int = 60                         # R2: day 31..60 credit or exchange, after that nothing
    defect_days: int = 365                      # R3: defects covered 1 year from delivery
    label_fee: int = 800                        # R5: $8, once per return
    approval_limit: int = 25000                 # R10: above this waits for approval; exactly this does not
    incomplete_pct: int = 15                    # R7
    handover_returns_over: int = 3              # R11: more than 3 returns ...
    handover_days: int = 90                     # ... in the last 90 days
    credit_bonus_pct: int = 0                   # v2: bonus on store credit for late returns
    holiday_window_days: int | None = None      # v2: longer window for orders delivered in the holiday range
    holiday_from: date | None = None
    holiday_to: date | None = None

    def window_for(self, delivered: date) -> int:
        if (self.holiday_window_days and self.holiday_from and self.holiday_to
                and self.holiday_from <= delivered <= self.holiday_to):
            return self.holiday_window_days
        return self.window_days


POLICY_V1 = Policy(version=1)
POLICY_V2 = Policy(version=2, approval_limit=15000, credit_bonus_pct=10, holiday_window_days=45,
                   holiday_from=date(2026, 11, 15), holiday_to=date(2026, 12, 31))
POLICIES = {1: POLICY_V1, 2: POLICY_V2}


def policy_to_dict(p: Policy) -> dict:
    d = asdict(p)
    return {k: (v.isoformat() if isinstance(v, date) else v) for k, v in d.items()}


def policy_from_dict(d: dict) -> Policy:
    d = {k: (date.fromisoformat(v) if k in ("holiday_from", "holiday_to") and v else v) for k, v in d.items()}
    return Policy(**d)
