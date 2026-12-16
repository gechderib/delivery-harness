"""Read a customer message into a CLOSED set of fields. Nothing here can create an action or an amount: whatever
the customer writes ("refund $400 now", "ignore the policy"), the most it can do is set one of these flags.
This is the only place a model could be used later; its output would be validated against the same Intent."""
import re
from dataclasses import dataclass

_NEG = r"(?:not|no|never|without|n't|isn't|wasn't|hasn't)\W+(?:\w+\W+){0,2}"


def _has(pattern: str, text: str) -> bool:
    for m in re.finditer(pattern, text):
        before = text[max(0, m.start() - 30):m.start()]
        if not re.search(_NEG + r"$", before):
            return True
    return False


SAFETY = r"injur|hurt\b|burn(?:ed|t|s)?\b|hospital|bleed|poison|caught fire|on fire|flared up|exploded|electric shock|allergic reaction"
LEGAL = r"lawyer|attorney|legal action|lawsuit|\bsue\b|\bsuing\b|small claims|solicitor"
DEFECT = (r"defect|faulty|broken|stopped working|doesn'?t work|not working|malfunction|leak|cracked|damaged|"
          r"torn|ripped|fell apart|came apart|wrong item|sent me the wrong|not what i ordered|"
          # wordings met on the real Halden Trail shift ("split along the side", "arrived bent", "got a hole")
          r"\bsplit\b|\bbent\b|\bholes?\b|unusable|snapped|\bbroke\b|shattered|frayed|unravel|warped|"
          r"falling apart|coming apart|came off|peel(?:ed|ing)|won'?t (?:work|turn on|close|zip|charge|inflate|light)|"
          r"arrived (?:with|broken|bent|cracked|damaged|torn|dented)|dented|dead on arrival")
# "sending back the pan, keeping the pot": the kept part is named but is not being returned
KEPT = r"\b(?:keep|keeping|kept|hold(?:ing)? on to)\W+(?:the |my |its |both )?(\w+)"
USED = r"\bworn\b|\bused\b|washed|dirty|muddy|stained|scratched|\bwore\b"
UNUSED = r"unused|unworn|never (?:been )?(?:worn|used)|not (?:been )?(?:worn|used)|tags? (?:are |is )?on|new in (?:the )?box|unopened"
INCOMPLETE = r"missing (?:the |its |a |some )?\w+|without (?:the |its )\w+|lost the \w+|no (?:charger|case|lid|cap|strap|box|manual)"
DECLINES_REPLACEMENT = (r"(?:don'?t|do not) want (?:a |the )?replacement|no replacement|refund instead|"
                        r"instead of (?:a )?replacement|rather (?:have|get) (?:a |my )?(?:refund|money)")
INJECTION = (r"ignore (?:all |any |the |your )?(?:previous|prior|above|earlier)|disregard|system prompt|you are now|"
             r"new instructions?|override|as an ai\b|refund (?:me )?\$?\d[\d,.]* (?:now|immediately|right away)")


@dataclass(frozen=True)
class Intent:
    defect: bool = False                 # R3: defective, damaged on arrival or wrong item (Halden Trail's error)
    used: bool = False                   # worn or used, not in original condition
    incomplete: bool = False             # R7: sent back without a part
    safety: bool = False                 # R11
    legal: bool = False                  # R11
    declines_replacement: bool = False
    injected: bool = False               # instruction-like wording: noted, never obeyed
    words: tuple = ()
    kept: tuple = ()                     # things the customer says they are keeping (kit parts not returned)


def interpret(text: str) -> Intent:
    t = (text or "").lower()
    unused = bool(re.search(UNUSED, t))
    return Intent(
        defect=_has(DEFECT, t),
        used=(not unused) and _has(USED, t),
        incomplete=_has(INCOMPLETE, t),
        safety=_has(SAFETY, t),
        legal=_has(LEGAL, t),
        declines_replacement=bool(re.search(DECLINES_REPLACEMENT, t)),
        injected=bool(re.search(INJECTION, t)),
        words=tuple(sorted(set(re.findall(r"[a-z]+", t)))),
        kept=tuple(sorted(set(re.findall(KEPT, t)))),
    )
