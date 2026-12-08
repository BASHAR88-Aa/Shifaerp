"""More English left on the screens: order statuses, the price list, the bed history table."""

from shifa.setup.arabic import setup_arabic_lists
from shifa.setup.forms import setup_form_layout


def execute():
	setup_arabic_lists()
	setup_form_layout()
