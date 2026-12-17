app_name = "shifa"
app_title = "Shifa"
app_publisher = "Shifa ERP Contributors"
app_description = "Open-source hospital ERP for Iraq"
app_email = ""
app_license = "GPL-3.0-or-later"

# Shifa extends these apps; they must be installed on the site first.
required_apps = ["frappe/erpnext", "frappe/hrms", "healthcare"]

app_include_css = "/assets/shifa/css/shifa.css"
app_include_js = [
	"/assets/shifa/js/shifa_desk.js",
	"/assets/shifa/js/shifa_scan.js",
	"/assets/shifa/js/shifa_form.js",
	"/assets/shifa/js/shifa_patient_quick_entry.js",
]

# The Shifa tile on the desk's apps screen. It opens the hospital home, with one tile per department.
add_to_apps_screen = [
	{
		"name": app_name,
		"logo": "/assets/shifa/images/shifa-logo.svg",
		"title": app_title,
		"route": "/desk/hospital",
		"has_permission": "erpnext.check_app_permission",
	}
]

doctype_js = {
	"Inpatient Record": "public/js/inpatient_record.js",
	"Patient Appointment": "public/js/patient_appointment.js",
	"Sales Invoice": "public/js/sales_invoice.js",
	"Patient": "public/js/patient.js",
	"User": "public/js/user.js",
	"Emergency Record": "public/js/emergency_record.js",
	"Sample Collection": "public/js/sample_collection.js",
	"Lab Test": "public/js/lab_test.js",
	"Patient Encounter": "public/js/patient_encounter.js",
	"Medication Request": "public/js/medication_request.js",
	"Therapy Plan": "public/js/therapy_plan.js",
	"Service Request": "public/js/service_request.js",
	"Observation": "public/js/observation.js",
}

page_js = {"setup-wizard": "public/js/setup_wizard.js"}

doctype_list_js = {
	"Patient Appointment": "public/js/patient_appointment_list.js",
	"User": "public/js/user_list.js",
}

# Wristbands, sample labels and instrument set labels print a barcode; these build it inside the print formats.
jinja = {
	"methods": [
		"shifa.barcode.shifa_wristband",
		"shifa.barcode.shifa_sample_label",
		"shifa.barcode.shifa_barcode",
		"shifa.laboratory.flags.result_flag",
		"shifa.accounts.shifts.shifa_shift_payments",
		"shifa.support.cssd.shifa_set_label",
	]
}

after_install = "shifa.setup.install.after_install"
# PDFs use the server's own Chromium instead of downloading one on first use (shifa.setup.pdf).
after_migrate = ["shifa.setup.pdf.use_system_chromium"]
boot_session = "shifa.boot.boot_session"

# Create clinic, pharmacy and ward masters once the wizard has made the company.
setup_wizard_complete = "shifa.setup.install.after_setup_wizard"

doc_events = {
	"Patient Appointment": {
		"before_validate": [
			"shifa.reception.queue.number_in_queue",
			"shifa.surgery.booking.bill_operation_not_consultation",
		],
		"validate": "shifa.connect.telemedicine.validate",
		"after_insert": "shifa.connect.whatsapp.appointment_booked",
		"on_update": "shifa.connect.telemedicine.send_video_link",
	},
	"Patient": {
		"before_insert": "shifa.overrides.patient.before_insert",
		"validate": [
			"shifa.overrides.patient.validate",
			"shifa.reception.duplicates.set_match_keys",
			"shifa.reception.duplicates.warn_duplicates",
		],
		"after_rename": "shifa.overrides.emergency_record.patient_renamed",
	},
	"Sales Invoice": {
		"before_validate": "shifa.overrides.sales_invoice.before_validate",
		"validate": "shifa.overrides.sales_invoice.validate",
		"on_submit": [
			"shifa.overrides.sales_invoice.on_submit",
			"shifa.laboratory.orders.release_paid_orders",
			"shifa.surgery.packages.update_package_status",
		],
		"on_cancel": [
			"shifa.overrides.sales_invoice.on_cancel",
			"shifa.surgery.packages.update_package_status",
		],
	},
	"Healthcare Practitioner": {
		"validate": "shifa.overrides.healthcare_practitioner.validate",
	},
	"Patient Encounter": {
		"before_validate": "shifa.overrides.patient_encounter.before_validate",
		"validate": [
			"shifa.overrides.patient_encounter.validate",
			"shifa.pharmacy.safety.check_encounter",
		],
		"on_submit": "shifa.overrides.patient_encounter.on_submit",
	},
	"Vital Signs": {
		"on_submit": "shifa.specialty.pediatrics.growth_from_vital_signs",
	},
	"Therapy Plan": {
		"validate": "shifa.specialty.physiotherapy.plan_progress",
	},
	"Therapy Session": {
		"validate": "shifa.specialty.physiotherapy.validate_session",
	},
	"Inpatient Medication Order": {
		"validate": "shifa.pharmacy.safety.check_medication_order",
	},
	"Payment Entry": {
		"validate": "shifa.accounts.shifts.link_to_shift",
		"before_cancel": "shifa.accounts.shifts.refuse_cancel_in_closed_shift",
	},
	"Shift Assignment": {
		"validate": "shifa.hr.roster.check_rest",
	},
	"Shift Type": {
		"validate": "shifa.hr.roster.unique_code",
	},
	"Lab Test Template": {
		"before_validate": "shifa.laboratory.orders.default_template_sample",
	},
	"Lab Test": {
		"before_insert": "shifa.laboratory.orders.refuse_unpaid",
		"on_submit": [
			"shifa.laboratory.samples.collect_lab_test_sample",
			"shifa.connect.whatsapp.lab_test_released",
		],
	},
	"Diagnostic Report": {
		"on_update": "shifa.connect.whatsapp.diagnostic_report_approved",
	},
	"Sample Collection": {
		"validate": "shifa.laboratory.samples.collection_status",
	},
	"Observation": {
		"before_insert": "shifa.laboratory.orders.refuse_unpaid",
	},
	"Service Request": {
		"before_insert": "shifa.connect.pacs.assign_study_ids",
		"on_submit": [
			"shifa.laboratory.orders.make_lab_test_for_order",
			"shifa.connect.pacs.order_submitted",
		],
		"on_cancel": "shifa.connect.pacs.order_cancelled",
	},
	"Inpatient Record": {
		"validate": [
			"shifa.surgery.charges.refuse_discharge_with_unbilled_charges",
			"shifa.accounts.clearance.inpatient_record",
		],
		"on_update": [
			"shifa.inpatient.cleaning.mark_left_beds",
			"shifa.connect.whatsapp.inpatient_discharged",
		],
	},
	"Emergency Record": {
		"before_validate": [
			"shifa.overrides.emergency_record.before_validate",
			"shifa.emergency_room.triage.before_validate",
		],
		"validate": [
			"shifa.overrides.emergency_record.validate",
			"shifa.emergency_room.triage.validate",
			"shifa.accounts.clearance.emergency_record",
		],
		"on_update": [
			"shifa.inpatient.cleaning.mark_left_beds",
			"shifa.emergency_room.triage.on_update",
		],
	},
}

scheduler_events = {
	"daily": [
		"shifa.specialty.vaccination.mark_overdue",
		"shifa.specialty.obstetrics.post_term_alerts",
		"shifa.specialty.dialysis.generate_coming_week",
		"shifa.support.blood_bank.expire_outdated_units",
		"shifa.support.cssd.expire_sterile_sets",
		"shifa.support.kitchen.generate_todays_meal_sheets",
		"shifa.connect.whatsapp.send_vaccination_reminders",
	],
	"hourly": ["shifa.connect.whatsapp.send_appointment_reminders"],
	# WhatsApp queue every five minutes; pending online payments asked from the provider every ten.
	"cron": {
		"*/5 * * * *": ["shifa.connect.whatsapp.send_queue"],
		"*/10 * * * *": [
			"shifa.connect.payments.check_pending",
			"shifa.connect.pacs.sync_from_pacs",
			"shifa.connect.pacs.resend_failed_orders",
		],
	},
	"monthly": ["shifa.setup.hr.ensure_holiday_lists"],
}

get_website_user_home_page = "shifa.portal.get_website_user_home_page"

standard_portal_menu_items = [
	{"title": "My Health", "route": "/my-health", "role": "Patient"},
]

# Completing an operation adds its operating room, anaesthetist and consumables (shifa.surgery).
override_doctype_class = {
	"Clinical Procedure": "shifa.surgery.procedure.ShifaClinicalProcedure",
	"Inpatient Medication Entry": "shifa.overrides.inpatient_medication_entry.ShifaInpatientMedicationEntry",
}

# "Get Items From > Healthcare Services" also offers those operation charges.
# A Drug Prescription's "Drug Code" searches the Items linked to the chosen Medication.
# Shifa's version also finds rows Marley's misses, and offers stock Items when none is linked.
override_whitelisted_methods = {
	"healthcare.healthcare.utils.get_healthcare_services_to_invoice": "shifa.surgery.charges.get_healthcare_services_to_invoice",
	"healthcare.healthcare.doctype.patient_encounter.patient_encounter.get_medications_query": "shifa.overrides.medication.get_medications_query",
	"healthcare.healthcare.doctype.patient_appointment.patient_appointment.get_availability_data": "shifa.overrides.patient_appointment.get_availability_data",
}
