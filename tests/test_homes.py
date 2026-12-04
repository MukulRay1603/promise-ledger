"""Affordable-home counts: one rule (app/homes.py) for the deal page and the County board, checked against the
hand-checked counts in evals/county-homes.json."""
import json
import unittest
from pathlib import Path

from app import deals, homes, ledger

ROOT = Path(__file__).resolve().parent.parent
GOLD = json.loads((ROOT / "evals" / "county-homes.json").read_text(encoding="utf-8"))


def claim(quote, cid="c", status="signed", doc="Resolution", **extra):
    return {"topic": "units", "quote": quote, "id": cid, "status": status, "document_type": doc, "date": "2024-01-01",
            "value": "", **extra}


class Rules(unittest.TestCase):
    def count(self, *claims):
        return homes.affordable_count(list(claims))

    def test_a_building_size_is_never_a_count(self):
        self.assertIsNone(self.count(claim("Queens Park Plaza is a 94-unit apartment community."))["count"])
        self.assertIsNone(self.count(claim("a 94-unit community", homes={"count": 94}, value="94 homes"))["count"])

    def test_restricted_count_out_of_a_total(self):
        found = self.count(claim("57 of the 94 units will remain income-restricted"))
        self.assertEqual((found["count"], found["of"]), (57, 94))

    def test_number_words_with_digits(self):
        self.assertEqual(self.count(claim("fifty nine (59) units of new affordable housing"))["count"], 59)
        self.assertEqual(self.count(claim("one hundred twenty one ( 121) units will be income -restricted"))["count"], 121)

    def test_the_adopted_record_beats_an_earlier_one_and_the_difference_is_shown(self):
        found = self.count(claim("175 affordable housing units at 60% AMI", "note", status="supported", doc="Fiscal note"),
                           claim("137 affordable units for seniors", "res", status="signed"))
        self.assertEqual((found["count"], found["claim_id"]), (137, "res"))
        self.assertEqual([(d["count"], d["claim_id"]) for d in found["differs"]], [(175, "note")])

    def test_an_income_tier_is_not_a_disagreement(self):
        found = self.count(claim("Of the 245 units, 26 units will be set-aside for families earning 50% AMI", "early",
                                 status="supported"),
                           claim("a 245-unit affordable community", "res"))
        self.assertEqual(found["count"], 245)
        self.assertEqual(found["differs"], [])

    def test_slides_lose_to_council_records(self):
        found = self.count(claim("• 370 affordable housing units", "slide", doc="Presentation"),
                           claim("will provide affordable housing for fifty seven (57) low-income households", "letter",
                                 status="supported", doc="Transmittal letter"))
        self.assertEqual((found["count"], found["claim_id"]), (57, "letter"))

    def test_accessible_units_are_not_counted(self):
        self.assertIsNone(self.count(claim("sixteen (16) units will be set aside for residents with mobility impairments"))["count"])

    def test_over_is_kept(self):
        found = self.count(claim("The project will provide over 100 affordable units"))
        self.assertEqual((found["count"], found["approx"]), (100, True))


class CountyRecords(unittest.TestCase):
    """Every real agreement against the hand-checked counts."""

    @classmethod
    def setUpClass(cls):
        cls.board = deals.county_board()
        cls.rows = {r["id"]: r for r in cls.board["deals"]}
        if not cls.rows:
            raise unittest.SkipTest("county records not seeded")

    def test_each_agreement_matches_the_hand_check(self):
        for want in GOLD["agreements"]:
            with self.subTest(want["id"]):
                row = self.rows[want["id"]]
                self.assertEqual(row["homes"], want["affordable"])
                self.assertEqual(row["homes_approx"], want["over"])
                if want["of"]:
                    self.assertEqual(row["total_homes"], want["of"])
                self.assertEqual([d["count"] for d in row["homes_differs"]], want["earlier_records_state"])

    def test_county_total(self):
        self.assertEqual(self.board["totals"]["homes"], GOLD["total"]["homes"])
        self.assertEqual(self.board["totals"]["deals_with_homes"], GOLD["total"]["agreements_with_a_count"])

    def test_deal_pages_say_the_same_as_the_board(self):
        store = deals.get_store()
        for deal in store.list_deals():
            if not deal.get("real"):
                continue
            with self.subTest(deal["id"]):
                page = deals.build_deal_review(deal, store.list_documents(deal["id"]))["summary"]
                row = self.rows[deal["id"]]
                self.assertEqual((page["homes_described"], page["homes_approx"]), (row["homes"], row["homes_approx"]))
                self.assertEqual(page["homes_differs"], row["homes_differs"])

    def test_stages_are_the_ledger_stages(self):
        self.assertIs(homes.STAGES, ledger.STATUSES)
