import datetime
import json
import string
from fractions import Fraction
from typing import Any, Dict, List, NamedTuple, Optional, Tuple

MAX_BYTES = 1000000
PROFILES = ("fannie-b-5-01-2023-07-12", "freddie-8202.5-2025-09-10", "fha-4000.1-iii-a-1-h-2026-08-12")
BASES = ("dwelling_only", "all_proceeds")
ROUNDINGS = ("half_up", "down")
KINDS = ("physical", "remote")
PURPOSES = ("repair", "contents", "living", "apply_to_loan")
SOURCES = ("dwelling", "contents", "living")


class InputError(Exception):
    pass


class Finding(NamedTuple):
    subject: str
    check: str
    severity: str
    message: str

    def line(self, name: str) -> str:
        return "%s %s %s %s: %s" % (name, self.subject, self.check, self.severity, self.message)


class Proceeds(NamedTuple):
    id: str
    date: datetime.date
    dwelling: Fraction
    contents: Fraction
    living: Fraction


class Inspection(NamedTuple):
    date: datetime.date
    kind: str
    final: bool


class Draw(NamedTuple):
    date: datetime.date
    amount: Fraction
    purpose: str
    consent: Optional[bool]
    source: str


class Claim(NamedTuple):
    profile: str
    days: int
    can_rebuild: bool
    borrower_repairs: bool
    base: str
    rounding: str
    proceeds: List[Proceeds]
    payoff: Tuple[Fraction, Fraction, Fraction]
    estimate: Optional[Fraction]
    other_funds: Optional[bool]
    approved: Optional[datetime.date]
    inspections: List[Inspection]
    draws: List[Draw]


def _no_float(text: str) -> Any:
    raise InputError("a float literal is not allowed; use a decimal string")


def _no_const(text: str) -> Any:
    raise InputError("invalid JSON constant " + text)


def show(text: str) -> str:
    return "".join(c if 32 <= ord(c) < 127 else "?" for c in text)[:40]


def obj(x: Any, what: str, req: List[str], opt: List[str]) -> Dict[str, Any]:
    if not isinstance(x, dict):
        raise InputError("%s must be an object" % what)
    for k in x:
        if k not in req and k not in opt:
            raise InputError("%s: unknown key %s" % (what, show(str(k))))
    for k in req:
        if k not in x:
            raise InputError("%s: missing key %s" % (what, k))
    return x


def flag(x: Any, what: str) -> bool:
    if not isinstance(x, bool):
        raise InputError("%s must be true or false" % what)
    return x


def text(x: Any, what: str, allowed: Tuple[str, ...]) -> str:
    if not isinstance(x, str) or x not in allowed:
        raise InputError("%s must be one of %s" % (what, ", ".join(allowed)))
    return x


def money(x: Any, what: str, zero: bool = True) -> Fraction:
    if not isinstance(x, str):
        raise InputError("%s must be a decimal string" % what)
    parts = x.split(".")
    ok = 1 <= len(parts) <= 2 and all(p != "" and all(c in string.digits for c in p) for p in parts)
    if not ok or len(parts[0]) > 12 or (len(parts) == 2 and len(parts[1]) > 2):
        raise InputError("%s must be a non-negative decimal string with at most 2 decimals" % what)
    value = Fraction(x)
    if value == 0 and not zero:
        raise InputError("%s must be greater than 0" % what)
    return value


def day(x: Any, what: str) -> datetime.date:
    ok = isinstance(x, str) and len(x) == 10 and x[4] == "-" and x[7] == "-"
    ok = ok and all(c in string.digits for c in x[:4] + x[5:7] + x[8:])
    if not ok:
        raise InputError("%s must be a date written YYYY-MM-DD" % what)
    try:
        d = datetime.date(int(x[:4]), int(x[5:7]), int(x[8:]))
    except ValueError:
        raise InputError("%s is not a real date" % what)
    if not 2000 <= d.year <= 2100:
        raise InputError("%s must be in the years 2000 to 2100" % what)
    return d


def rows(x: Any, what: str, low: int, high: int) -> List[Any]:
    if not isinstance(x, list) or not low <= len(x) <= high:
        raise InputError("%s must list %d to %d entries" % (what, low, high))
    return x


def parse_proceeds(x: Any, what: str) -> Proceeds:
    o = obj(x, what, ["id", "date", "dwelling", "contents", "living_expenses"], [])
    pid = o["id"]
    if not isinstance(pid, str) or not 1 <= len(pid) <= 20 or not all(c in string.ascii_letters + string.digits + "_-" for c in pid):
        raise InputError("%s.id must be 1 to 20 letters, digits, - or _" % what)
    return Proceeds(pid, day(o["date"], what + ".date"), money(o["dwelling"], what + ".dwelling"), money(o["contents"], what + ".contents"),
                    money(o["living_expenses"], what + ".living_expenses"))


def parse_inspection(x: Any, what: str) -> Inspection:
    o = obj(x, what, ["date", "kind", "final"], [])
    return Inspection(day(o["date"], what + ".date"), text(o["kind"], what + ".kind", KINDS), flag(o["final"], what + ".final"))


def parse_draw(x: Any, what: str) -> Draw:
    o = obj(x, what, ["date", "amount", "purpose"], ["borrower_consent", "source"])
    purpose = text(o["purpose"], what + ".purpose", PURPOSES)
    if "source" in o and purpose != "apply_to_loan":
        raise InputError("%s.source is only allowed for apply_to_loan" % what)
    consent = flag(o["borrower_consent"], what + ".borrower_consent") if "borrower_consent" in o else None
    return Draw(day(o["date"], what + ".date"), money(o["amount"], what + ".amount", False), purpose, consent, text(o.get("source", "dwelling"), what + ".source", SOURCES))


def parse_claim(raw: Any) -> Claim:
    o = obj(raw, "claim file", ["profile", "days_delinquent_at_loss", "can_rebuild", "borrower_repairs", "threshold_base", "rounding", "proceeds", "payoff",
                                "inspections", "draws"], ["repair_estimate", "borrower_other_funds", "repair_plan_approved_on"])
    days = o["days_delinquent_at_loss"]
    if isinstance(days, bool) or not isinstance(days, int) or not 0 <= days <= 3650:
        raise InputError("days_delinquent_at_loss must be a whole number from 0 to 3650")
    pay = obj(o["payoff"], "payoff", ["upb", "accrued_interest", "advances"], [])
    proceeds = [parse_proceeds(r, "proceeds[%d]" % i) for i, r in enumerate(rows(o["proceeds"], "proceeds", 1, 20))]
    if len({p.id for p in proceeds}) != len(proceeds):
        raise InputError("proceeds ids must be unique")
    return Claim(text(o["profile"], "profile", PROFILES), days, flag(o["can_rebuild"], "can_rebuild"), flag(o["borrower_repairs"], "borrower_repairs"),
                 text(o["threshold_base"], "threshold_base", BASES), text(o["rounding"], "rounding", ROUNDINGS), proceeds,
                 (money(pay["upb"], "payoff.upb"), money(pay["accrued_interest"], "payoff.accrued_interest"), money(pay["advances"], "payoff.advances")),
                 money(o["repair_estimate"], "repair_estimate") if "repair_estimate" in o else None,
                 flag(o["borrower_other_funds"], "borrower_other_funds") if "borrower_other_funds" in o else None,
                 day(o["repair_plan_approved_on"], "repair_plan_approved_on") if "repair_plan_approved_on" in o else None,
                 [parse_inspection(r, "inspections[%d]" % i) for i, r in enumerate(rows(o["inspections"], "inspections", 0, 50))],
                 [parse_draw(r, "draws[%d]" % i) for i, r in enumerate(rows(o["draws"], "draws", 0, 100))])


def load_claim(data: bytes) -> Claim:
    if len(data) > MAX_BYTES:
        raise InputError("file is larger than %d bytes" % MAX_BYTES)
    try:
        raw = json.loads(data.decode("utf-8"), parse_float=_no_float, parse_constant=_no_const)
    except (UnicodeDecodeError, ValueError, RecursionError):
        raise InputError("not valid UTF-8 JSON")
    return parse_claim(raw)
