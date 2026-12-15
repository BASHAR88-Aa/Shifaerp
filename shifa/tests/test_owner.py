import frappe
from frappe.tests import IntegrationTestCase

from shifa.owner import TREND_DAYS, get_owner_dashboard


class TestOwnerDashboard(IntegrationTestCase):
	def test_the_day_in_numbers(self):
		data = get_owner_dashboard()
		self.assertEqual(len(data["trend"]), TREND_DAYS)
		self.assertEqual(data["trend"][-1]["date"], data["date"])
		self.assertEqual(data["trend"][-1]["revenue"], data["revenue"])
		for key in ("cash_received", "cash_boxes", "activity", "inpatients", "beds", "owed", "service_lines", "top_doctors"):
			self.assertIn(key, data)

	def test_only_the_management_sees_it(self):
		frappe.set_user("Guest")
		try:
			self.assertRaises(frappe.PermissionError, get_owner_dashboard)
		finally:
			frappe.set_user("Administrator")
