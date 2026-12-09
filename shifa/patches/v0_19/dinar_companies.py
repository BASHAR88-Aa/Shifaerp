"""Companies the setup wizard left on another currency (the Albanian lek, "L") move to dinars."""

from shifa.setup.install import use_dinar_companies


def execute():
	use_dinar_companies()
