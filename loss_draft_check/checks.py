import datetime
from fractions import Fraction
from typing import List, Optional

from .model import Claim, Finding, Inspection
from .rules import LATE_DAYS, LATE_SHARE, ONE_PAYMENT, excess, first_draw_cap, fmt, to_cents

ZERO = Fraction(0)


def add(out: List[Finding], subject: str, check: str, severity: str, message: str) -> None:
    out.append(Finding(subject, check, severity, message))


def compare(out: List[Finding], subject: str, check: str, cap: Fraction, stated: Fraction) -> None:
    add(out, subject, check, "info" if stated <= cap else "error", "max %s vs stated %s" % (fmt(cap), fmt(stated)))


def latest(items: List[Inspection], day: datetime.date) -> Optional[Inspection]:
    ok = [i for i in items if i.date <= day]
    return max(ok, key=lambda i: i.date) if ok else None


def evaluate(c: Claim) -> List[Finding]:
    out: List[Finding] = []
    fha, freddie = c.profile.startswith("fha"), c.profile.startswith("freddie")
    late = c.days >= LATE_DAYS
    dwelling = sum((p.dwelling for p in c.proceeds), ZERO)
    contents = sum((p.contents for p in c.proceeds), ZERO)
    living = sum((p.living for p in c.proceeds), ZERO)
    p = dwelling if c.base == "dwelling_only" else dwelling + contents + living
    e = excess(p, sum(c.payoff, ZERO))
    names = ["d%d" % (i + 1) for i in range(len(c.draws))]
    order = sorted(range(len(c.draws)), key=lambda i: (c.draws[i].date, i))
    repairs = [i for i in order if c.draws[i].purpose == "repair"]
    applies = [i for i in order if c.draws[i].purpose == "apply_to_loan"]
    from_dwelling = [i for i in order if c.draws[i].purpose == "repair" or (c.draws[i].purpose == "apply_to_loan" and c.draws[i].source == "dwelling")]

    # status-branch
    add(out, "claim", "status-branch", "info", "%s, %d days delinquent at loss%s" % ("delinquent" if late else "current", c.days, "; FHA has no status limits" if fha else ""))
    if c.profile.startswith("fannie") and not c.can_rebuild:
        applied = sum((c.draws[i].amount for i in applies if c.draws[i].source == "dwelling"), ZERO)
        if applied != dwelling:
            add(out, "claim", "status-branch", "error", "cannot rebuild: dwelling %s must all be applied to the loan vs stated %s" % (fmt(dwelling), fmt(applied)))
        for i in repairs:
            add(out, names[i], "status-branch", "error", "cannot rebuild: no repair draw allowed vs stated %s" % fmt(c.draws[i].amount))
    if freddie:
        found = [t for t, on in (("cannot rebuild", not c.can_rebuild), ("apply to debt", bool(applies)),
                                 ("proceeds over repair estimate", c.estimate is not None and p > c.estimate)) if on]
        add(out, "claim", "status-branch", "info", "8202.5(b) report triggers: %s" % (", ".join(found) if found else "none"))
        if c.days == LATE_DAYS:
            add(out, "claim", "status-branch", "warn", "31 days exactly is delinquent here; the inspection wording says more than 31")

    # contents-living
    add(out, "claim", "contents-living", "info", "%s: P %s (dwelling %s, contents %s, living %s)" % (c.base, fmt(p), fmt(dwelling), fmt(contents), fmt(living)))
    for purpose, label, total in (("contents", "contents", contents), ("living", "living", living)):
        paid = sum((d.amount for d in c.draws if d.purpose == purpose or (d.purpose == "apply_to_loan" and d.source == purpose)), ZERO)
        if paid > total:
            add(out, "claim", "contents-living", "error", "%s draws %s vs proceeds %s" % (label, fmt(paid), fmt(total)))
    for i in applies:
        d = c.draws[i]
        if d.source != "dwelling":
            ok = fha and d.consent is True
            add(out, names[i], "contents-living", "info" if ok else "error",
                "%s money applied to the loan with %s vs stated %s" % (d.source, "borrower consent" if ok else "no allowed consent", fmt(d.amount)))

    # initial-draw
    if fha:
        add(out, "claim", "initial-draw", "info", "FHA has no dollar cap on repair draws")
        for i in repairs:
            d = c.draws[i]
            if c.approved is None or d.date < c.approved:
                add(out, names[i], "initial-draw", "error", "repair draw dated %s before plan approval %s" % (d.date, c.approved if c.approved else "(none given)"))
            else:
                add(out, names[i], "initial-draw", "info", "repair draw dated %s on or after plan approval %s" % (d.date, c.approved))
    elif repairs:
        cap = first_draw_cap(p, e, late, c.rounding)
        add(out, "claim", "initial-draw", "info", "%s first draw cap %s from P %s and E %s" % ("delinquent" if late else "current", fmt(cap), fmt(p), fmt(e)))
        compare(out, names[repairs[0]], "initial-draw", cap, c.draws[repairs[0]].amount)

    # later-draws
    if not fha:
        capped = late and p > ONE_PAYMENT
        later = to_cents(LATE_SHARE * p, c.rounding)
        for i in repairs[1:]:
            d = c.draws[i]
            if capped:
                compare(out, names[i], "later-draws", later, d.amount)
            seen = latest([x for x in c.inspections if x.kind == "physical" or not capped], d.date)
            if seen is None:
                add(out, names[i], "later-draws", "error", "no inspection on or before %s" % d.date)
            else:
                add(out, names[i], "later-draws", "info", "inspection %s %s on or before %s" % (seen.date, seen.kind, d.date))
        if capped:
            for k, x in enumerate(c.inspections):
                if x.kind == "remote":
                    add(out, "i%d" % (k + 1), "later-draws", "error", "remote inspection dated %s on a delinquent loan; a physical one is needed" % x.date)
    total = ZERO
    finish: Optional[int] = None
    for i in from_dwelling:
        total += c.draws[i].amount
        if finish is None and total >= dwelling:
            finish = i
    paid = sum((c.draws[i].amount for i in from_dwelling), ZERO)
    bucket = "P" if c.base == "dwelling_only" else "dwelling"
    add(out, "claim", "later-draws", "info" if paid <= dwelling else "error", "repair and loan draws total %s vs %s %s" % (fmt(paid), bucket, fmt(dwelling)))
    if finish is not None and paid == dwelling:
        if c.draws[finish].amount < 1:
            add(out, names[finish], "later-draws", "info", "cent residue %s carried by the finishing draw" % fmt(c.draws[finish].amount))
        if repairs and not fha and late and p > ONE_PAYMENT and not any(x.final and x.kind == "physical" and x.date <= c.draws[finish].date for x in c.inspections):
            add(out, names[finish], "later-draws", "error", "no final inspection on or before %s for the draw that finishes %s" % (c.draws[finish].date, bucket))

    # apply-to-loan
    own = [i for i in applies if c.draws[i].source == "dwelling"]
    given = sum((c.draws[i].amount for i in own), ZERO)
    if own and fha:
        if c.estimate is None:
            add(out, "claim", "apply-to-loan", "error", "repair_estimate is needed to apply money to the loan vs stated %s" % fmt(given))
        elif p > c.estimate:
            compare(out, "claim", "apply-to-loan", p - c.estimate, given)
        elif p < c.estimate and c.other_funds is False:
            compare(out, "claim", "apply-to-loan", p, given)
        else:
            add(out, "claim", "apply-to-loan", "error", "not allowed unless P is above the estimate, or below it with no other funds vs stated %s" % fmt(given))
    elif own and c.profile.startswith("fannie"):
        ok = not c.can_rebuild or not c.borrower_repairs
        add(out, "claim", "apply-to-loan", "info" if ok else "error", "allowed only when the borrower cannot rebuild or is not repairing vs stated %s" % fmt(given))
    elif own and freddie:
        if c.borrower_repairs:
            add(out, "claim", "apply-to-loan", "warn", "servicer may apply only as law and the Security Instrument allow vs stated %s" % fmt(given))
        else:
            add(out, "claim", "apply-to-loan", "info", "borrower is not repairing: application allowed vs stated %s" % fmt(given))
    return out
