app_name = "shifa"
app_title = "Shifa"
app_publisher = "Shifa ERP Contributors"
app_description = "Open-source hospital ERP for Iraq"
app_email = ""
app_license = "GPL-3.0-or-later"

# Shifa extends these apps; they must be installed on the site first.
required_apps = ["frappe/erpnext", "frappe/hrms", "healthcare"]

app_include_css = "/assets/shifa/css/shifa.css"

after_install = "shifa.setup.install.after_install"

# Re-apply Iraqi defaults after the ERPNext setup wizard, which overwrites
# currency, country and language with whatever the user picked.
setup_wizard_complete = "shifa.setup.install.after_setup_wizard"

doc_events = {
	"Patient": {
		"validate": "shifa.overrides.patient.validate",
	},
}
