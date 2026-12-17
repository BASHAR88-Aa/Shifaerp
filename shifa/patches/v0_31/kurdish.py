"""Central Kurdish (Sorani) for staff: enable the language; missing phrases fall back to Arabic."""

from shifa.kurdish import setup_kurdish


def execute():
	setup_kurdish()
