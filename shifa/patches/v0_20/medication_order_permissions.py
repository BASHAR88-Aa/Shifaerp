"""Only nurses could make an inpatient medication order, so the doctor could not order a ward
patient's doses."""

from shifa.setup.staff import setup_staff_permissions


def execute():
	setup_staff_permissions()
