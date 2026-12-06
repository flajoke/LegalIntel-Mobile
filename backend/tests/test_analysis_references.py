from datetime import date
import unittest

from scripts.update_analysis_references import rate_periods


class ReferenceRefreshTests(unittest.TestCase):
    def rows(self, latest="04.12.2026"):
        return [["Дата", "Ставка"], [latest, "14,00"], ["01.12.2025", "16,50"]]

    def test_weekend_uses_observed_friday_without_inventing_a_new_rate(self):
        for day in (5, 6):
            with self.subTest(day=day):
                periods, observed = rate_periods(self.rows(), date(2026, 12, day))
                self.assertEqual(observed, date(2026, 12, 4))
                self.assertEqual(periods[-1], {"from": "2026-12-04", "percent": "14.00"})

    def test_missing_friday_is_not_hidden_by_weekend(self):
        with self.assertRaises(ValueError): rate_periods(self.rows("03.12.2026"), date(2026, 12, 6))

    def test_missing_monday_or_old_week_is_not_extrapolated(self):
        for latest, through in (("04.12.2026", date(2026, 12, 7)), ("27.11.2026", date(2026, 12, 6))):
            with self.subTest(latest=latest, through=through):
                with self.assertRaises(ValueError): rate_periods(self.rows(latest), through)

    def test_future_rows_and_conflicting_values_are_rejected(self):
        with self.assertRaises(ValueError): rate_periods(self.rows("07.12.2026"), date(2026, 12, 6))
        with self.assertRaises(ValueError): rate_periods(self.rows() + [["04.12.2026", "15,00"]], date(2026, 12, 6))
