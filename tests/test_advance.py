import unittest
from datetime import date
from decimal import Decimal
from unittest.mock import patch

from nuts import advance_admin, advance_logic, tariff_logic as db


def form(**changes):
    result = dict(electricity_contract_id="3", gas_contract_id="4",
                  water_contract_id="", amount_eur="175,50", cadence="monthly",
                  valid_from="2026-11-01", valid_until="",
                  first_due_on="2026-11-25", notes="Stroom en gas samen")
    result.update(changes)
    return result


class AdvanceTests(unittest.TestCase):
    def test_joint_advance_is_one_amount_linked_to_two_contracts(self):
        contracts = [
            dict(id=3, commodity="electricity", valid_from=date(2026, 9, 10),
                 valid_until=None),
            dict(id=4, commodity="gas", valid_from=date(2026, 9, 10),
                 valid_until=None),
        ]
        writes = []
        with patch.object(db, "rows", side_effect=[contracts, []]), \
                patch.object(db, "execute", side_effect=lambda _c, sql, params: writes.append((sql, params)) or 42):
            advance_logic.save_schedule(object(), form())
        self.assertEqual(len(writes), 3)
        self.assertEqual(writes[0][1][0], Decimal("175.50"))
        self.assertEqual(writes[1][1], (42, "electricity", 3))
        self.assertEqual(writes[2][1], (42, "gas", 4))

    def test_water_cannot_share_an_advance_with_energy(self):
        with self.assertRaisesRegex(db.InputError, "één contract"):
            advance_logic.parse_form(form(water_contract_id="5"))

    def test_quarterly_advance_keeps_amount_per_payment(self):
        parsed = advance_logic.parse_form(form(cadence="quarterly",
                                               electricity_contract_id="",
                                               gas_contract_id="",
                                               water_contract_id="5"))
        self.assertEqual(parsed["amount_eur"], Decimal("175.50"))
        self.assertEqual(parsed["cadence"], "quarterly")
        self.assertEqual(parsed["contracts"], {"water": 5})

    def test_previous_same_scope_closes_at_new_start(self):
        contracts = [
            dict(id=3, commodity="electricity", valid_from=date(2026, 9, 10),
                 valid_until=None),
            dict(id=4, commodity="gas", valid_from=date(2026, 9, 10),
                 valid_until=None),
        ]
        old = [dict(id=8, valid_from=date(2026, 9, 10),
                    valid_until=None, first_due_on=date(2026, 9, 25))]
        links = [dict(schedule_id=8, contract_id=3),
                 dict(schedule_id=8, contract_id=4)]
        writes = []
        with patch.object(db, "rows", side_effect=[contracts, old, links]), \
                patch.object(db, "execute", side_effect=lambda _c, sql, params: writes.append((sql, params)) or 42):
            advance_logic.save_schedule(object(), form())
        self.assertEqual(writes[0][1], (date(2026, 11, 1), 8))

    def test_joint_plan_blocks_overlapping_separate_plan(self):
        contracts = [dict(id=3, commodity="electricity",
                          valid_from=date(2026, 9, 10), valid_until=None)]
        old = [dict(id=8, valid_from=date(2026, 9, 10),
                    valid_until=None, first_due_on=date(2026, 9, 25))]
        links = [dict(schedule_id=8, contract_id=3),
                 dict(schedule_id=8, contract_id=4)]
        with patch.object(db, "rows", side_effect=[contracts, old, links]):
            with self.assertRaisesRegex(db.InputError, "gezamenlijk"):
                advance_logic.save_schedule(
                    object(), form(gas_contract_id=""))

    def test_contract_end_caps_advance_period(self):
        contracts = [dict(id=3, commodity="electricity",
                          valid_from=date(2026, 9, 10),
                          valid_until=date(2027, 1, 1))]
        writes = []
        with patch.object(db, "rows", side_effect=[contracts, []]), \
                patch.object(db, "execute", side_effect=lambda _c, sql, params: writes.append((sql, params)) or 42):
            advance_logic.save_schedule(
                object(), form(gas_contract_id=""))
        self.assertEqual(writes[0][1][3], date(2027, 1, 1))

    def test_void_advance_does_not_delete_history(self):
        writes = []
        with patch.object(db, "one", return_value={"status": "active"}), \
                patch.object(db, "execute", side_effect=lambda _c, sql, params: writes.append((sql, params))):
            advance_logic.void_schedule(object(), 7)
        self.assertIn("status='void'", writes[0][0])
        self.assertEqual(writes[0][1], (7,))

    def test_existing_advance_due_date_can_be_corrected(self):
        row = dict(status="active", valid_from=date(2026, 9, 15),
                   valid_until=None)
        writes = []
        with patch.object(db, "one", return_value=row), \
                patch.object(db, "execute", side_effect=lambda _c, sql, params: writes.append((sql, params))):
            advance_logic.change_first_due(
                object(), {"id": "2", "first_due_on": "2026-11-01"})
        self.assertIn("SET first_due_on=%s", writes[0][0])
        self.assertEqual(writes[0][1], (date(2026, 11, 1), 2))

    def test_due_date_before_schedule_start_is_rejected(self):
        row = dict(status="active", valid_from=date(2026, 9, 15),
                   valid_until=None)
        with patch.object(db, "one", return_value=row), \
                patch.object(db, "execute") as write:
            with self.assertRaisesRegex(db.InputError, "geldigheidsperiode"):
                advance_logic.change_first_due(
                    object(), {"id": "2", "first_due_on": "2026-09-01"})
        write.assert_not_called()

    def test_page_explains_joint_advance(self):
        contracts = [dict(id=3, commodity="electricity", supplier="Energie BV",
                          valid_from=date(2026, 9, 10), valid_until=None)]
        with patch.object(db, "rows", side_effect=[contracts, []]):
            rendered = advance_admin.page(object(), "csrf-test")
        self.assertIn('action="/advance"', rendered)
        self.assertIn("Eén gezamenlijk voorschot", rendered)
        self.assertIn("Energie BV", rendered)

    def test_active_advance_has_visible_date_edit_form(self):
        active = dict(id=2, amount_eur=Decimal("321"), cadence="monthly",
                      valid_from=date(2026, 9, 15), valid_until=None,
                      first_due_on=date(2026, 11, 3), status="active",
                      notes=None, contract_names="electricity: EnergieDirect + gas: EnergieDirect")
        with patch.object(db, "rows", side_effect=[[], [active]]):
            rendered = advance_admin.page(object(), "csrf-test")
        self.assertIn('action="/advance-due"', rendered)
        self.assertIn('value="2026-11-03"', rendered)
        self.assertIn("Datum opslaan", rendered)


if __name__ == "__main__":
    unittest.main()
