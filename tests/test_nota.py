import unittest
from datetime import date
from decimal import Decimal
from unittest.mock import patch

from nuts import nota
from nuts.nota import contract_year, scheduled_payments, summarize


def tariff(identifier, commodity, component, amount, flow="import", register="all",
           basis=None):
    return dict(id=identifier, commodity=commodity, component=component,
                flow=flow, register_code=register,
                basis=basis or ("per_kwh" if commodity == "electricity" else "per_m3"),
                amount_eur=Decimal(amount), includes_vat=True, vat_rate=Decimal("0.21"),
                band_quantity=None, valid_from=date(2026, 9, 15), valid_until=None,
                source_kind="supplier", contract_from=date(2026, 9, 15),
                contract_until=None)


class NotaTests(unittest.TestCase):
    def setUp(self):
        self.start = date(2026, 9, 15)
        self.end = date(2027, 9, 15)
        self.today = date(2026, 11, 10)
        self.monthly = []
        for year in range(2022, 2026):
            for month in range(1, 13):
                self.monthly.append(dict(
                    usage_month=date(year, month, 1),
                    electricity_quality="complete", gas_quality="complete",
                    import_low_kwh=Decimal("30"), import_high_kwh=Decimal("30"),
                    export_low_kwh=Decimal("0"), export_high_kwh=Decimal("0"),
                    gas_m3=Decimal("15")))
        self.rules = [tariff(1, "electricity", "supply", "0.20", register="low"),
                      tariff(2, "electricity", "supply", "0.20", register="high"),
                      tariff(3, "gas", "supply", "1.00"),
                      tariff(4, "electricity", "fixed_supply", "10", "none", basis="per_month"),
                      tariff(5, "electricity", "energy_tax", "0.10"),
                      tariff(6, "electricity", "network", "300", "none", basis="per_year"),
                      tariff(7, "electricity", "tax_credit", "-300", "none", basis="per_year"),
                      tariff(8, "gas", "fixed_supply", "5", "none", basis="per_month"),
                      tariff(9, "gas", "energy_tax", "0.20"),
                      tariff(10, "gas", "network", "100", "none", basis="per_year")]
        self.policies = [dict(starts_on=self.start, ends_on=date(2027, 1, 1),
                              electricity_policy="saldering"),
                         dict(starts_on=date(2027, 1, 1), ends_on=self.end,
                              electricity_policy="separate_import_export")]
        self.advance = dict(id=7, amount_eur=Decimal("100"), cadence="monthly",
                            valid_from=self.start, valid_until=self.end,
                            first_due_on=self.start, status="active")

    def test_contract_year_is_15_september_through_14_september(self):
        self.assertEqual(contract_year(self.start, self.today),
                         (self.start, self.end))
        self.assertEqual(contract_year(self.start, date(2027, 9, 14)),
                         (self.start, self.end))
        self.assertEqual(contract_year(self.start, date(2027, 9, 15)),
                         (self.end, date(2028, 9, 15)))

    def test_joint_advance_counts_once_and_adjusts_remaining_payments(self):
        payments = scheduled_payments([self.advance, self.advance], self.start, self.end)
        self.assertEqual(len(payments), 12)
        self.assertEqual(sum(amount for _, amount in payments), Decimal("1200"))
        result = summarize(self.start, self.end, self.today, self.monthly, [],
                           self.rules, self.policies, [self.advance, self.advance])
        self.assertTrue(result["complete"])
        self.assertEqual(result["scheduled_eur"], Decimal("1200"))
        self.assertEqual(result["remaining_count"], 10)
        self.assertEqual(result["scheduled_past_eur"], Decimal("200"))
        self.assertEqual(result["required_per_remaining_eur"],
                         (result["expected_cost_eur"] - Decimal("200")) / Decimal(10))

    def test_delayed_november_first_payment_still_has_twelve_terms(self):
        delayed = dict(self.advance, amount_eur=Decimal("321"),
                       first_due_on=date(2026, 11, 1), valid_until=None)
        payments = scheduled_payments([delayed, delayed], self.start, self.end)
        self.assertEqual(len(payments), 12)
        self.assertEqual(payments[0][0], date(2026, 11, 1))
        self.assertEqual(payments[-1][0], date(2027, 10, 1))
        result = summarize(self.start, self.end, self.today, self.monthly, [],
                           self.rules, self.policies, [delayed, delayed])
        self.assertEqual(result["scheduled_eur"], Decimal("3852"))
        self.assertEqual(result["scheduled_past_eur"], Decimal("321"))
        self.assertEqual(result["remaining_count"], 11)
        self.assertEqual(result["scheduled_after_end_count"], 1)
        self.assertEqual(result["required_per_remaining_eur"],
                         (result["expected_cost_eur"] - Decimal("321")) / Decimal(11))

    def test_payment_due_today_counts_as_planned_and_year_usage_is_visible(self):
        delayed = dict(self.advance, amount_eur=Decimal("321"),
                       first_due_on=date(2026, 11, 1), valid_until=None)
        today = date(2026, 12, 1)
        result = summarize(self.start, self.end, today, self.monthly, [],
                           self.rules, self.policies, [delayed])
        self.assertEqual(result["scheduled_past_count"], 2)
        self.assertEqual(result["scheduled_past_eur"], Decimal("642"))
        self.assertEqual(result["remaining_count"], 10)
        self.assertEqual(result["first_scheduled_on"], date(2026, 11, 1))
        self.assertEqual(result["last_scheduled_on"], today)
        self.assertEqual(result["next_scheduled_on"], date(2027, 1, 1))
        self.assertEqual(result["import_kwh"].quantize(Decimal("0.001")),
                         Decimal("720.000"))
        self.assertEqual(result["gas_m3"].quantize(Decimal("0.001")),
                         Decimal("180.000"))
        with patch.object(nota, "report", return_value=result):
            rendered = nota.page(object(), today)
        self.assertIn("Verwacht jaarverbruik", rendered)
        self.assertIn("720 kWh", rendered)
        self.assertIn("180 m³", rendered)
        self.assertIn("2026-12-01", rendered)
        self.assertIn("dagen in het contractjaar", rendered)
        self.assertIn("Voorschotten invoeren of corrigeren", rendered)

    def test_new_amount_assigns_each_contract_month_only_once(self):
        old = dict(self.advance, valid_until=date(2027, 1, 1),
                   first_due_on=date(2026, 11, 1))
        new = dict(self.advance, id=8, amount_eur=Decimal("110"),
                   valid_from=date(2027, 1, 1), valid_until=None,
                   first_due_on=date(2027, 3, 1))
        payments = scheduled_payments([old, new], self.start, self.end)
        self.assertEqual(len(payments), 12)
        self.assertEqual([amount for _, amount in payments].count(Decimal("100")), 4)
        self.assertEqual([amount for _, amount in payments].count(Decimal("110")), 8)

    def test_missing_register_rate_blocks_annual_total(self):
        result = summarize(self.start, self.end, self.today, self.monthly, [],
                           self.rules[1:], self.policies, [self.advance])
        self.assertIsNone(result["expected_cost_eur"])
        self.assertIsNone(result["required_per_remaining_eur"])
        self.assertIsNotNone(result["gas_eur"])

    def test_missing_usage_blocks_adjustment(self):
        result = summarize(self.start, self.end, self.today, [], [],
                           self.rules, self.policies, [self.advance])
        self.assertIsNone(result["expected_cost_eur"])
        self.assertIsNone(result["electricity_eur"])
        self.assertIsNone(result["gas_eur"])
        self.assertIsNone(result["import_kwh"])
        self.assertIsNone(result["gas_m3"])
        with patch.object(nota, "report", return_value=result):
            rendered = nota.page(object(), self.today)
        self.assertIn("onbekend", rendered)
        self.assertIn("ontbreken nog gegevens", rendered)

    def test_missing_fixed_charge_blocks_total(self):
        result = summarize(self.start, self.end, self.today, self.monthly, [],
                           [rule for rule in self.rules if rule["id"] != 8],
                           self.policies, [self.advance])
        self.assertIsNone(result["expected_cost_eur"])
        self.assertIsNone(result["gas_eur"])
        self.assertIsNotNone(result["gas_m3"])


if __name__ == "__main__":
    unittest.main()
