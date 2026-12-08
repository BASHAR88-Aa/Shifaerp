"""Nurses and reception could not discharge a patient (no access to the stay's encounters and
tests), and no one but the System Manager could open or write a discharge summary."""

from shifa.setup.staff import setup_staff_permissions


def execute():
	setup_staff_permissions()
