"""The mold: the versioned description a product is built from. Every value says where it came from:
  confirmed:<person>   a person's answer contained it
  brief                taken from the order text / Week 2 brief, not confirmed by anyone
  default              nobody settled it; the harness chose, and says so
Decisions we made without being told are listed under `defaults`, with the question asked and the answer recorded."""
import dataclasses
import json
import pathlib
from dataclasses import dataclass, field

from harness.halden.policy import POLICY_V1, Policy


@dataclass
class Param:
    value: object
    source: str
    note: str = ""


@dataclass
class Default:
    id: str
    decision: str          # what the harness does
    reason: str            # why it is a gap and what the alternatives are
    asked: str | None      # persona asked, or None
    answer: str = ""       # their answer, verbatim (a person must read it; we do not parse it)
    status: str = "default kept: needs a person's read"


@dataclass
class Mold:
    product_id: str
    version: int
    client: str
    request: str
    params: dict[str, Param] = field(default_factory=dict)
    defaults: list[Default] = field(default_factory=list)
    policy_page: dict = field(default_factory=dict)
    conversation: str = ""
    notes: list[str] = field(default_factory=list)

    def policy(self, version: int = 1) -> Policy:
        vals = {k: p.value for k, p in self.params.items() if k in Policy.__dataclass_fields__}
        return dataclasses.replace(POLICY_V1, version=version, **vals)

    def to_dict(self) -> dict:
        return dataclasses.asdict(self)

    def write(self, directory: str = "molds") -> pathlib.Path:
        d = pathlib.Path(directory)
        d.mkdir(parents=True, exist_ok=True)
        path = d / f"{self.product_id}.v{self.version}.json"
        path.write_text(json.dumps(self.to_dict(), indent=2))
        return path
