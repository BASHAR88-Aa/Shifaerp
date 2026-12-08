from shifa.setup.staff import setup_staff_permissions


def execute():
	"""Doctors could not pick a medicine, reception an appointment type, the cashier a patient, and
	nurses a bed: open read access on those records to the jobs that need them."""
	setup_staff_permissions()
