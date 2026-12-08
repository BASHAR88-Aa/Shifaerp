"""Lab samples, and a Sample Collection for every new lab order (see shifa.laboratory.orders)."""

from shifa.laboratory.orders import setup_lab_orders


def execute():
	setup_lab_orders()
