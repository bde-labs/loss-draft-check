# loss-draft-check

Check mortgage insurance loss-draft repair draws against one restated rule set.

[![Checks](https://github.com/bde-labs/loss-draft-check/actions/workflows/checks.yml/badge.svg)](https://github.com/bde-labs/loss-draft-check/actions/workflows/checks.yml) ![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue) ![Zero Dependencies](https://img.shields.io/badge/dependencies-none-brightgreen) ![MIT License](https://img.shields.io/badge/license-MIT-green)

## Quickstart

Run directly with `uvx` or install with `pipx` (Python 3.9+, zero dependencies):

```sh
# Run without installing. Pass a file on your machine.
uvx --from git+https://github.com/bde-labs/loss-draft-check loss-draft-check path/to/claim.json

# Or install as a CLI command, then pass a local file
pipx install git+https://github.com/bde-labs/loss-draft-check
loss-draft-check path/to/claim.json

# Or clone the repository and run the module
git clone https://github.com/bde-labs/loss-draft-check.git && cd loss-draft-check
python3 -B -m loss_draft_check samples/current_ok.json
```

A clean run of the bundled sample prints:

```
samples/current_ok.json claim status-branch info: current, 10 days delinquent at loss
samples/current_ok.json claim contents-living info: dwelling_only: P 95000.00 (dwelling 95000.00, contents 0.00, living 0.00)
samples/current_ok.json claim initial-draw info: current first draw cap 40000.00 from P 95000.00 and E 0.00
samples/current_ok.json d1 initial-draw info: max 40000.00 vs stated 40000.00
samples/current_ok.json d2 later-draws info: inspection 2026-02-20 remote on or before 2026-03-01
samples/current_ok.json d3 later-draws info: inspection 2026-03-25 physical on or before 2026-04-01
samples/current_ok.json claim later-draws info: repair and loan draws total 95000.00 vs P 95000.00
files: 1, errors: 0, warnings: 0
```

## Contributing

Bug reports and sanitized fixtures are welcome. Open an [issue](https://github.com/bde-labs/loss-draft-check/issues) or start a [discussion](https://github.com/bde-labs/loss-draft-check/discussions). Run `bash check` from the repository root to verify all tests offline.

This is an engineering checker on **made-up** mortgage insurance loss-draft files. It is not legal or financial advice. It checks the repair draws of one claim against one rule set: Fannie Mae Servicing Guide B-5-01 (07/12/2023), Freddie Mac Guide 8202.5 (effective 09/10/2025) or HUD Handbook 4000.1 III.A.1.h.iii (issued August 12, 2026). The rules are restated by section number and date; no Guide text is copied. Python 3 standard library only, no network, no files written.

## Use

    python3 -B -m loss_draft_check CLAIM_FILE [CLAIM_FILE ...]
    bash check

A claim file is JSON (see `samples/`). Money is a decimal string with at most 2 decimals; a float literal, an unknown key or a bad date exits 2. Output is one line per finding, `<file> <claim, dN or iN> <check-id> <severity>: <expected> vs <stated>`, then `files: N, errors: X, warnings: W`. `dN` is the Nth entry of `draws` and `iN` the Nth entry of `inspections`. Exit 0 with no `error`, 1 with at least one, 2 for bad input or usage.

## Checks

- `status-branch`: fewer than 31 `days_delinquent_at_loss` is current, otherwise delinquent. Fannie Mae with `can_rebuild` false must apply all dwelling money to the loan, so a repair draw is an `error`. Freddie Mac lists the 8202.5(b) report triggers present (cannot rebuild, apply to debt, proceeds over the repair estimate) and warns at exactly 31 days, because its table says "31 or more" and its inspection rule says "more than 31".
- `contents-living`: P is the dwelling proceeds (`dwelling_only`) or all proceeds (`all_proceeds`). Contents and living-expense money is paid to the borrower; applying it to the loan (a draw with `source` contents or living) is an `error`, except for FHA with `borrower_consent` true.
- `initial-draw`: E = P less the payoff (unpaid balance, interest and advances), not below 0. Current: the first repair draw is at most the smaller of P and the largest of 40,000, 33 percent of P and E. Delinquent: P of 5,000.00 or less may be paid at once; otherwise the first draw is at most the smaller of 25 percent of P and the larger of 10,000 and E. Percentages round per `rounding` (half up, or down). FHA has no dollar cap; a repair draw before `repair_plan_approved_on` is an `error`.
- `later-draws`: each repair draw after the first needs an inspection dated on or before it (Fannie Mae and Freddie Mac). Delinquent with P above 5,000.00: each later draw is at most 25 percent of P, only physical inspections count, a remote inspection is an `error`, and the draw that finishes dwelling proceeds (P under `dwelling_only`) needs a final physical inspection on or before it. Repair draws plus dwelling loan applications may not exceed dwelling proceeds; a finishing draw below 1.00 is reported as the cent residue.
- `apply-to-loan`: FHA allows it only above the repair estimate (the excess only) or below it when the borrower has no other funds. Fannie Mae allows it when `can_rebuild` or `borrower_repairs` is false. Freddie Mac warns that the servicer may apply only as law and the Security Instrument allow, unless `borrower_repairs` is false.

## Open facts and the choices made here

The excess in the Guides is read as proceeds less payoff. Rounding and the way days delinquent are counted are inputs. One inspection can serve several draws because the rule is a date test. A supplemental payment does not restart the limits: P is the sum of all proceeds in the file. Freddie Mac Guide 8202.5 was not re-read on the day of the Goal's re-check, so confirm its effective date. Out of scope: VA, USDA and Ginnie-only rules, HECM, interest on held funds, report deadlines, contractor rules, mortgage insurer and flood claims, and computing days delinquent.
