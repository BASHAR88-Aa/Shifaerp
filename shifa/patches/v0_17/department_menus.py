"""Hospital-only jobs see only the hospital's department menus (see setup_module_profiles)."""

from shifa.setup.staff import setup_module_profiles


def execute():
	setup_module_profiles()
