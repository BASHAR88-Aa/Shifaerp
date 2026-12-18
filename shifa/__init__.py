__version__ = "0.1.0"

try:
	from shifa.kurdish import patch as _patch_kurdish

	_patch_kurdish()
except ImportError:  # Frappe not importable (e.g. building the package)
	pass
