"""PDFs without a download on first use.

Frappe makes PDFs with a headless Chromium. Unless told where one is (common_site_config
"chromium_path"), it downloads its own the first time someone presses PDF, which fails on a
hospital network without internet. The Shifa image already carries Debian's headless Chromium;
point Frappe at it, or at any Chromium installed on the server."""

import os
import shutil

import frappe

CANDIDATES = ("chromium-headless-shell", "chromium", "chromium-browser", "google-chrome", "google-chrome-stable")
KEY = "chromium_path"


def system_chromium():
	for name in CANDIDATES:
		if path := shutil.which(name):
			return path
	return None


def use_system_chromium():
	"""after_install / after_migrate. Leaves a working path chosen by the administrator alone."""
	from frappe.installer import update_site_config

	if shutil.which(frappe.get_common_site_config().get(KEY) or ""):
		return
	path = system_chromium()
	if not path:
		return
	common_config = os.path.join(frappe.utils.get_bench_path(), "sites", "common_site_config.json")
	if not os.access(common_config, os.W_OK):
		return
	update_site_config(KEY, path, validate=False, site_config_path=common_config)
