"""Loss-draft release arithmetic: Fannie Mae B-5-01, Freddie Mac 8202.5 and HUD 4000.1 III.A.1.h.iii."""
from fractions import Fraction

CURRENT_FLOOR = Fraction(40000)
CURRENT_SHARE = Fraction(33, 100)
LATE_SHARE = Fraction(1, 4)
LATE_FLOOR = Fraction(10000)
ONE_PAYMENT = Fraction(5000)
LATE_DAYS = 31


def to_cents(x: Fraction, rounding: str) -> Fraction:
    """Round to the cent: half up, or down (truncate)."""
    n = x * 100
    q = (n * 2 + 1) // 2 if rounding == "half_up" else n // 1
    return Fraction(q, 100)


def fmt(x: Fraction) -> str:
    n = int(x * 100)
    return "%d.%02d" % (n // 100, n % 100)


def excess(proceeds: Fraction, owed: Fraction) -> Fraction:
    """The amount by which the proceeds exceed the payoff, never below 0."""
    return max(proceeds - owed, Fraction(0))


def first_draw_cap(p: Fraction, e: Fraction, delinquent: bool, rounding: str) -> Fraction:
    """Largest first repair draw for Fannie Mae and Freddie Mac."""
    if not delinquent:
        return min(p, max(CURRENT_FLOOR, to_cents(CURRENT_SHARE * p, rounding), e))
    if p <= ONE_PAYMENT:
        return p
    return min(to_cents(LATE_SHARE * p, rounding), max(LATE_FLOOR, e))
