"""The cashier could open patients and admissions but not run the Daily Outpatient Register or the
Inpatient Statement: running a report needs "report" access to the doctype it reads."""

from shifa.setup.staff import setup_staff_permissions


def execute():
	setup_staff_permissions()
