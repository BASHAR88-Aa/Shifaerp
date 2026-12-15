from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from shifa.setup import pdf


class TestPdf(IntegrationTestCase):
	def test_points_frappe_at_the_servers_chromium(self):
		with (
			patch.object(pdf.frappe, "get_common_site_config", return_value={}),
			patch.object(pdf.shutil, "which", side_effect=lambda name: "/usr/bin/chromium-headless-shell" if name == "chromium-headless-shell" else None),
			patch.object(pdf.os, "access", return_value=True),
			patch("frappe.installer.update_site_config") as update,
		):
			pdf.use_system_chromium()
		self.assertEqual(update.call_args.args[:2], (pdf.KEY, "/usr/bin/chromium-headless-shell"))

	def test_keeps_a_working_path(self):
		with (
			patch.object(pdf.frappe, "get_common_site_config", return_value={pdf.KEY: "/opt/chrome"}),
			patch.object(pdf.shutil, "which", return_value="/opt/chrome"),
			patch("frappe.installer.update_site_config") as update,
		):
			pdf.use_system_chromium()
		update.assert_not_called()
