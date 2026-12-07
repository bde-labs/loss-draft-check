import contextlib
import io
import json
import os
import unittest
from fractions import Fraction
from typing import Any, Dict, List, Optional

from loss_draft_check.checks import evaluate
from loss_draft_check.cli import main
from loss_draft_check.model import InputError, load_claim
from loss_draft_check.rules import first_draw_cap, fmt

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FANNIE, FREDDIE, FHA = "fannie-b-5-01-2023-07-12", "freddie-8202.5-2025-09-10", "fha-4000.1-iii-a-1-h-2026-08-12"


def draw(date: str, amount: str, purpose: str = "repair", **more: Any) -> Dict[str, Any]:
    o: Dict[str, Any] = {"date": date, "amount": amount, "purpose": purpose}
    o.update(more)
    return o


def insp(date: str, kind: str = "physical", final: bool = False) -> Dict[str, Any]:
    return {"date": date, "kind": kind, "final": final}


def claim(profile: str = FANNIE, days: int = 0, dwelling: str = "95000.00", upb: str = "210000.00", draws: Optional[List[Dict[str, Any]]] = None,
          inspections: Optional[List[Dict[str, Any]]] = None, contents: str = "0.00", **more: Any) -> Dict[str, Any]:
    o: Dict[str, Any] = {
        "profile": profile, "days_delinquent_at_loss": days, "can_rebuild": True, "borrower_repairs": True, "threshold_base": "dwelling_only",
        "rounding": "half_up", "proceeds": [{"id": "P1", "date": "2026-01-10", "dwelling": dwelling, "contents": contents, "living_expenses": "0.00"}],
        "payoff": {"upb": upb, "accrued_interest": "0.00", "advances": "0.00"}, "inspections": inspections or [], "draws": draws or []}
    o.update(more)
    return o


def lines(o: Dict[str, Any]) -> List[str]:
    return [f.line("x") for f in evaluate(load_claim(json.dumps(o).encode("utf-8")))]


def has(out: List[str], text: str) -> bool:
    return any(text in x for x in out)


def run(args: List[str]) -> List[Any]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = main(args)
    return [code, out.getvalue(), err.getvalue()]


def cap(p: str, upb: str, late: bool, rounding: str = "half_up") -> str:
    value = Fraction(p)
    return fmt(first_draw_cap(value, max(value - Fraction(upb), Fraction(0)), late, rounding))


class LossDraftTests(unittest.TestCase):
    def test_current_first_draw_caps(self) -> None:
        for profile in (FANNIE, FREDDIE):
            out = lines(claim(profile, 10, draws=[draw("2026-02-01", "40000.01")]))
            self.assertTrue(has(out, "d1 initial-draw error: max 40000.00 vs stated 40000.01"))
            self.assertTrue(has(lines(claim(profile, 10, draws=[draw("2026-02-01", "40000.00")])), "d1 initial-draw info: max 40000.00 vs stated 40000.00"))
        self.assertEqual(cap("300000.00", "252000.00", False), "99000.00")
        self.assertEqual(cap("121212.13", "210000.00", False), "40000.00")
        self.assertEqual(cap("121212.14", "210000.00", False), "40000.01")
        self.assertEqual(cap("18500.00", "210000.00", False), "18500.00")

    def test_delinquent_first_draw_caps(self) -> None:
        self.assertEqual(cap("5000.00", "210000.00", True), "5000.00")
        self.assertEqual(cap("5000.01", "210000.00", True), "1250.00")
        self.assertEqual(cap("95000.00", "210000.00", True), "10000.00")
        self.assertEqual(cap("300000.00", "252000.00", True), "48000.00")
        self.assertEqual(cap("40000.04", "210000.00", True), "10000.00")
        self.assertEqual(cap("40000.04", "210000.00", True, "down"), "10000.00")
        self.assertEqual(cap("121212.13", "210000.00", False, "down"), "40000.00")
        self.assertEqual(cap("121212.14", "210000.00", False, "down"), "40000.00")

    def test_delinquent_five_draws_and_final_inspection(self) -> None:
        one = lines(claim(FANNIE, 45, dwelling="5000.00", draws=[draw("2026-02-01", "5000.00")]))
        self.assertFalse(has(one, " error: "))
        five = [draw("2026-02-01", "1250.00"), draw("2026-02-15", "1250.00"), draw("2026-03-01", "1250.00"), draw("2026-03-15", "1250.00"), draw("2026-04-01", "0.01")]
        out = lines(claim(FANNIE, 45, dwelling="5000.01", draws=five, inspections=[insp("2026-02-10")]))
        self.assertTrue(has(out, "d5 later-draws error: no final inspection on or before 2026-04-01 for the draw that finishes P"))
        self.assertTrue(has(out, "d5 later-draws info: cent residue 0.01 carried by the finishing draw"))
        done = lines(claim(FANNIE, 45, dwelling="5000.01", draws=five, inspections=[insp("2026-02-10"), insp("2026-04-01", final=True)]))
        self.assertFalse(has(done, " error: "))

    def test_delinquent_later_draws(self) -> None:
        later = [draw("2026-02-01", "10000.00"), draw("2026-03-01", "23750.01")]
        out = lines(claim(FANNIE, 45, draws=later, inspections=[insp("2026-02-20")]))
        self.assertTrue(has(out, "d2 later-draws error: max 23750.00 vs stated 23750.01"))
        self.assertTrue(has(lines(claim(FANNIE, 45, draws=[draw("2026-02-01", "10000.00"), draw("2026-03-01", "23750.00")], inspections=[insp("2026-02-20")])),
                            "d2 later-draws info: max 23750.00 vs stated 23750.00"))
        self.assertTrue(has(lines(claim(FANNIE, 45, dwelling="300000.00", upb="252000.00", draws=[draw("2026-02-01", "48000.01")])), "d1 initial-draw error: max 48000.00 vs stated 48000.01"))
        seq = [draw("2026-02-01", "10000.00"), draw("2026-03-01", "10000.01"), draw("2026-04-01", "10000.01"), draw("2026-05-01", "10000.01"), draw("2026-06-01", "0.01")]
        ok = lines(claim(FANNIE, 45, dwelling="40000.04", draws=seq, inspections=[insp("2026-02-20"), insp("2026-06-01", final=True)]))
        self.assertFalse(has(ok, " error: "))
        remote = lines(claim(FANNIE, 45, draws=later[:1], inspections=[insp("2026-02-20", "remote")]))
        self.assertTrue(has(remote, "i1 later-draws error: remote inspection dated 2026-02-20 on a delinquent loan; a physical one is needed"))
        skipped = lines(claim(FANNIE, 0, draws=[draw("2026-02-01", "40000.00"), draw("2026-03-01", "1000.00")]))
        self.assertTrue(has(skipped, "d2 later-draws error: no inspection on or before 2026-03-01"))
        self.assertFalse(has(lines(claim(FANNIE, 0, draws=[draw("2026-02-01", "40000.00"), draw("2026-03-01", "1000.00")], inspections=[insp("2026-02-20", "remote")])), " error: "))
        small_late_single = lines(claim(FANNIE, 45, dwelling="5000.00", draws=[draw("2026-02-01", "5000.00")], inspections=[insp("2026-02-10", "remote")]))
        self.assertFalse(has(small_late_single, " error: "))
        small_late_two = lines(claim(FANNIE, 45, dwelling="5000.00", draws=[draw("2026-02-01", "2500.00"), draw("2026-03-01", "2500.00")], inspections=[insp("2026-02-20", "remote")]))
        self.assertFalse(has(small_late_two, " error: "))
        self.assertTrue(has(small_late_two, "d2 later-draws info: inspection 2026-02-20 remote on or before 2026-03-01"))
        over_thresh_remote = lines(claim(FANNIE, 45, dwelling="5000.01", draws=[draw("2026-02-01", "1250.00"), draw("2026-03-01", "1250.00")], inspections=[insp("2026-02-20", "remote")]))
        self.assertTrue(has(over_thresh_remote, "d2 later-draws error: no inspection on or before 2026-03-01"))
        self.assertTrue(has(over_thresh_remote, "i1 later-draws error: remote inspection dated 2026-02-20 on a delinquent loan; a physical one is needed"))

    def test_freddie_31_days_and_fannie_cannot_rebuild(self) -> None:
        out = lines(claim(FREDDIE, 31, draws=[draw("2026-02-01", "10000.00")]))
        self.assertTrue(has(out, "claim status-branch warn: 31 days exactly is delinquent here; the inspection wording says more than 31"))
        self.assertTrue(has(out, "claim initial-draw info: delinquent first draw cap 10000.00"))
        self.assertFalse(has(lines(claim(FREDDIE, 30, draws=[draw("2026-02-01", "10000.00")])), " warn: "))
        self.assertFalse(has(lines(claim(FANNIE, 31, draws=[draw("2026-02-01", "10000.00")])), " warn: "))
        bad = lines(claim(FANNIE, 0, can_rebuild=False, draws=[draw("2026-02-01", "30000.00")]))
        self.assertTrue(has(bad, "d1 status-branch error: cannot rebuild: no repair draw allowed vs stated 30000.00"))
        applied = lines(claim(FANNIE, 0, can_rebuild=False, draws=[draw("2026-02-01", "95000.00", "apply_to_loan")]))
        self.assertFalse(has(applied, " error: "))
        applied_late = lines(claim(FANNIE, 45, can_rebuild=False, draws=[draw("2026-02-01", "95000.00", "apply_to_loan")]))
        self.assertFalse(has(applied_late, " error: "))
        mixed_late = claim(FREDDIE, 45, dwelling="10000.00", draws=[draw("2026-02-01", "2500.00"), draw("2026-03-01", "7500.00", "apply_to_loan")])
        self.assertTrue(has(lines(mixed_late), "d2 later-draws error: no final inspection on or before 2026-03-01 for the draw that finishes P"))
        mixed_late["inspections"] = [insp("2026-03-01", final=True)]
        self.assertFalse(has(lines(mixed_late), " error: "))
        trig = lines(claim(FREDDIE, 0, can_rebuild=False, repair_estimate="50000.00", draws=[draw("2026-02-01", "1000.00", "apply_to_loan")]))
        self.assertTrue(has(trig, "8202.5(b) report triggers: cannot rebuild, apply to debt, proceeds over repair estimate"))
        self.assertTrue(has(trig, "claim apply-to-loan warn: servicer may apply only as law and the Security Instrument allow vs stated 1000.00"))

    def test_fha_plan_and_apply_to_loan(self) -> None:
        o = claim(FHA, 0, dwelling="80000.00", upb="150000.00", repair_estimate="60000.00", repair_plan_approved_on="2026-02-01",
                  draws=[draw("2026-01-20", "30000.00"), draw("2026-02-15", "30000.00"), draw("2026-03-01", "20000.00", "apply_to_loan")])
        out = lines(o)
        self.assertTrue(has(out, "d1 initial-draw error: repair draw dated 2026-01-20 before plan approval 2026-02-01"))
        self.assertTrue(has(out, "d2 initial-draw info: repair draw dated 2026-02-15 on or after plan approval 2026-02-01"))
        self.assertTrue(has(out, "claim apply-to-loan info: max 20000.00 vs stated 20000.00"))
        o["draws"][2]["amount"] = "20000.01"
        self.assertTrue(has(lines(o), "claim apply-to-loan error: max 20000.00 vs stated 20000.01"))
        small = claim(FHA, 0, dwelling="50000.00", repair_estimate="60000.00", borrower_other_funds=False, draws=[draw("2026-03-01", "5000.00", "apply_to_loan")])
        self.assertTrue(has(lines(small), "claim apply-to-loan info: max 50000.00 vs stated 5000.00"))
        small["borrower_other_funds"] = True
        self.assertTrue(has(lines(small), "claim apply-to-loan error: not allowed"))
        self.assertTrue(has(lines(claim(FANNIE, 0, draws=[draw("2026-03-01", "5000.00", "apply_to_loan")])), "claim apply-to-loan error: allowed only when"))

    def test_contents_and_living_money(self) -> None:
        applied = draw("2026-03-01", "5000.00", "apply_to_loan", source="contents")
        out = lines(claim(FHA, 0, contents="5000.00", draws=[applied]))
        self.assertTrue(has(out, "d1 contents-living error: contents money applied to the loan with no allowed consent vs stated 5000.00"))
        consent = draw("2026-03-01", "5000.00", "apply_to_loan", source="contents", borrower_consent=True)
        self.assertTrue(has(lines(claim(FHA, 0, contents="5000.00", draws=[consent])), "d1 contents-living info: contents money applied to the loan with borrower consent"))
        self.assertTrue(has(lines(claim(FANNIE, 0, contents="5000.00", draws=[consent])), "d1 contents-living error:"))
        over = lines(claim(FANNIE, 0, contents="100.00", draws=[draw("2026-03-01", "100.01", "contents")]))
        self.assertTrue(has(over, "claim contents-living error: contents draws 100.01 vs proceeds 100.00"))
        over_apply = lines(claim(FHA, 0, contents="5000.00", draws=[
            draw("2026-03-01", "5000.00", "contents"),
            draw("2026-03-02", "5000.00", "apply_to_loan", source="contents", borrower_consent=True),
        ]))
        self.assertTrue(has(over_apply, "claim contents-living error: contents draws 10000.00 vs proceeds 5000.00"))
        over_living = lines(claim(FHA, 0, proceeds=[{"id": "P1", "date": "2026-01-10", "dwelling": "95000.00", "contents": "0.00", "living_expenses": "1000.00"}], draws=[
            draw("2026-03-01", "1000.01", "apply_to_loan", source="living", borrower_consent=True),
        ]))
        self.assertTrue(has(over_living, "claim contents-living error: living draws 1000.01 vs proceeds 1000.00"))
        both = lines(claim(FANNIE, 0, contents="100.00", threshold_base="all_proceeds"))
        self.assertTrue(has(both, "all_proceeds: P 95100.00"))
        double_count = lines(claim(FANNIE, 0, dwelling="100.00", contents="100.00", threshold_base="all_proceeds", draws=[
            draw("2026-02-01", "200.00", "repair"),
            draw("2026-02-02", "100.00", "contents"),
        ]))
        self.assertTrue(has(double_count, "claim later-draws error: repair and loan draws total 200.00 vs dwelling 100.00"))
        separate_ok = lines(claim(FANNIE, 0, dwelling="100.00", contents="100.00", threshold_base="all_proceeds", draws=[
            draw("2026-02-01", "100.00", "repair"),
            draw("2026-02-02", "100.00", "contents"),
        ]))
        self.assertFalse(has(separate_ok, " error: "))
        self.assertTrue(has(separate_ok, "claim later-draws info: repair and loan draws total 100.00 vs dwelling 100.00"))
        late_all = claim(FANNIE, 45, dwelling="4000.00", contents="2000.00", threshold_base="all_proceeds", draws=[
            draw("2026-02-01", "1500.00"),
            draw("2026-03-01", "1500.00"),
            draw("2026-04-01", "1000.00"),
            draw("2026-04-02", "2000.00", "contents"),
        ], inspections=[insp("2026-02-20")])
        self.assertTrue(has(lines(late_all), "d3 later-draws error: no final inspection on or before 2026-04-01 for the draw that finishes dwelling"))
        late_all["inspections"].append(insp("2026-04-01", final=True))
        self.assertFalse(has(lines(late_all), " error: "))

    def test_bad_input(self) -> None:
        good = json.dumps(claim()).encode("utf-8")
        self.assertRaises(InputError, load_claim, good.replace(b'"95000.00"', b"95000.5"))
        for key, value in (("profile", "va"), ("days_delinquent_at_loss", True), ("rounding", "up"), ("extra", 1), ("inspections", "x"), ("threshold_base", "none")):
            self.assertRaises(InputError, load_claim, json.dumps(claim(**{key: value})).encode("utf-8"))
        self.assertRaises(InputError, load_claim, json.dumps(claim(draws=[draw("2026-02-30", "1.00")])).encode("utf-8"))
        self.assertRaises(InputError, load_claim, json.dumps(claim(draws=[draw("2026-02-01", "0.00")])).encode("utf-8"))
        self.assertRaises(InputError, load_claim, json.dumps(claim(draws=[draw("2026-02-01", "1.00", source="contents")])).encode("utf-8"))
        self.assertRaises(InputError, load_claim, b"[1]")
        self.assertRaises(InputError, load_claim, bytes([255]))

    def test_cli_and_samples(self) -> None:
        self.assertEqual(run([])[0:2], [2, ""])
        self.assertEqual(run(["--x"])[2], "error: expected one or more claim files" + chr(10))
        code, out, err = run([os.path.join(ROOT, "samples", "float.json")])
        self.assertEqual((code, out), (2, ""))
        self.assertTrue(err.endswith("a float literal is not allowed; use a decimal string" + chr(10)))
        self.assertEqual(run([os.path.join(ROOT, "samples", "missing.json")])[0], 2)
        for name, want in (("current_ok", 0), ("late_ok", 0), ("late_five", 1), ("no_rebuild", 1), ("fha_apply", 1)):
            code, out, err = run([os.path.join(ROOT, "samples", name + ".json")])
            self.assertEqual(code, want, name)
            self.assertTrue(all(32 <= ord(c) < 127 or c == chr(10) for c in out))


if __name__ == "__main__":
    unittest.main()
