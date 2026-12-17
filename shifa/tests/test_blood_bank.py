"""Blood bank: the compatibility rules, donor eligibility, screening (a reactive test discards the
donation and defers the donor), separation and shelf lives, selection of compatible units (the
patient's group first, then the earliest expiry), crossmatch, issue, transfusion, expiry and billing,
with the Odoo suite's test values."""

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, getdate, nowdate

from shifa.setup.support import SUPPORT_ITEMS, setup_support_services
from shifa.shifa.report.blood_stock.blood_stock import execute as blood_stock
from shifa.support.blood_bank import expire_outdated_units, is_compatible, unbilled_blood
from shifa.tests.test_accounts import company, make_patient
from shifa.tests.test_dental import bill

NEGATIVE = {f: "Non-reactive" for f in ("hiv_result", "hbv_result", "hcv_result", "syphilis_result", "malaria_result")}


def donor(gender="Male", group="O Negative"):
	return frappe.get_doc(
		{"doctype": "Blood Donor", "donor_name": f"متبرع {frappe.generate_hash(length=4)}", "gender": gender, "blood_group": group}
	).insert()


def unit(group, component="Packed Red Cells", days_ago=0):
	return frappe.get_doc(
		{"doctype": "Blood Unit", "blood_group": group, "component": component, "collection_date": add_days(nowdate(), -days_ago)}
	).insert()


class TestBloodBank(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		setup_support_services()

	def setUp(self):
		# start from an empty shelf
		frappe.db.sql("update `tabBlood Unit` set status='Discarded' where status in ('Available', 'Reserved', 'Quarantine')")

	def test_compatibility_rules(self):
		self.assertTrue(is_compatible("AB Positive", "O Negative", "Packed Red Cells"))
		self.assertTrue(is_compatible("A Positive", "O Positive", "Packed Red Cells"))
		self.assertFalse(is_compatible("A Negative", "A Positive", "Packed Red Cells"))
		self.assertFalse(is_compatible("O Positive", "A Positive", "Packed Red Cells"))
		self.assertTrue(is_compatible("O Positive", "AB Negative", "Fresh Frozen Plasma"))
		self.assertFalse(is_compatible("AB Positive", "O Positive", "Fresh Frozen Plasma"))
		self.assertFalse(is_compatible("A Positive", "O Positive", "Whole Blood"))
		self.assertTrue(is_compatible("A Positive", "A Negative", "Whole Blood"))

	def test_donation_release_and_deferral(self):
		man = donor()
		self.assertTrue(man.eligible)
		self.assertRaises(frappe.ValidationError, frappe.get_doc({"doctype": "Blood Donation", "donor": man.name, "haemoglobin": 11}).insert)
		self.assertRaises(frappe.ValidationError, frappe.get_doc({"doctype": "Blood Donation", "donor": man.name, "weight": 45}).insert)
		donation = frappe.get_doc({"doctype": "Blood Donation", "donor": man.name, "weight": 70, "haemoglobin": 14}).insert()
		whole = frappe.get_all("Blood Unit", filters={"blood_donation": donation.name}, fields=["status", "component", "expiry_date"])
		self.assertEqual([(u.status, u.component) for u in whole], [("Quarantine", "Whole Blood")])
		self.assertEqual(getdate(whole[0].expiry_date), getdate(add_days(nowdate(), 35)))
		self.assertRaises(frappe.ValidationError, donation.release)
		donation.reload()
		donation.update(NEGATIVE)
		donation.save()
		donation.release()
		available = frappe.get_all(
			"Blood Unit", filters={"blood_donation": donation.name, "status": "Available"}, fields=["component", "expiry_date", "volume"]
		)
		self.assertEqual(sorted(u.component for u in available), ["Fresh Frozen Plasma", "Packed Red Cells", "Platelets"])
		platelets = next(u for u in available if u.component == "Platelets")
		self.assertEqual(getdate(platelets.expiry_date), getdate(add_days(nowdate(), 5)))
		self.assertEqual(platelets.volume, 50)
		man.reload()
		self.assertFalse(man.eligible)
		self.assertEqual(man.donation_count, 1)
		self.assertEqual(getdate(man.next_eligible_date), getdate(add_days(nowdate(), 90)))
		# a second donation is refused until then
		self.assertRaises(frappe.ValidationError, frappe.get_doc({"doctype": "Blood Donation", "donor": man.name}).insert)

		# a woman waits four months
		woman = donor("Female", "B Positive")
		bad = frappe.get_doc({"doctype": "Blood Donation", "donor": woman.name, **NEGATIVE, "hcv_result": "Reactive"}).insert()
		bad.release()
		bad.reload()
		self.assertEqual(bad.status, "Discarded")
		statuses = frappe.get_all("Blood Unit", filters={"blood_donation": bad.name}, pluck="status")
		self.assertEqual(set(statuses), {"Discarded"})
		woman.reload()
		self.assertTrue(woman.permanently_deferred)
		self.assertFalse(woman.eligible)
		self.assertEqual(getdate(woman.next_eligible_date), getdate(add_days(nowdate(), 120)))

	def test_single_bag_stays_whole_blood(self):
		d = frappe.get_doc({"doctype": "Blood Donation", "donor": donor().name, "bag_type": "Single Bag", **NEGATIVE}).insert()
		d.release()
		units = frappe.get_all("Blood Unit", filters={"blood_donation": d.name}, fields=["status", "component"])
		self.assertEqual([(u.status, u.component) for u in units], [("Available", "Whole Blood")])

	def test_temporary_deferral(self):
		d = donor()
		d.append("deferrals", {"reason": "سفر إلى منطقة ملاريا", "deferred_until": add_days(nowdate(), 30)})
		d.save()
		self.assertFalse(d.eligible)
		self.assertEqual(getdate(d.deferred_until), getdate(add_days(nowdate(), 30)))
		self.assertFalse(d.permanently_deferred)

	def test_request_crossmatch_issue_transfuse_and_bill(self):
		patient = make_patient()
		frappe.db.set_value("Patient", patient.name, "blood_group", "A Positive")
		o_neg = unit("O Negative", days_ago=30)
		a_pos = unit("A Positive")
		unit("B Positive")
		old_a = unit("A Positive", days_ago=50)  # past the 42 days of packed red cells
		self.assertLess(getdate(old_a.expiry_date), getdate(nowdate()))
		request = frappe.get_doc({"doctype": "Blood Request", "patient": patient.name, "units": 2, "company": company()}).insert()
		self.assertEqual(request.blood_group, "A Positive")
		request.select_units()
		request.reload()
		self.assertEqual(request.status, "Requested")
		# the patient's own group first, then a compatible group; the expired unit is ignored
		self.assertEqual([row.blood_unit for row in request.crossmatches], [a_pos.name, o_neg.name])
		self.assertEqual({frappe.db.get_value("Blood Unit", u, "status") for u in (a_pos.name, o_neg.name)}, {"Reserved"})
		self.assertRaises(frappe.ValidationError, request.issue)
		request.reload()
		request.crossmatches[1].result = "Incompatible"
		request.save()
		self.assertEqual(frappe.db.get_value("Blood Unit", o_neg.name, "status"), "Available")
		request.crossmatches[0].result = "Compatible"
		request.save()
		self.assertEqual(request.status, "Crossmatched")
		self.assertEqual(request.crossmatches[0].tested_by, frappe.session.user)
		request.issue()
		request.reload()
		self.assertEqual(request.status, "Issued Out")
		self.assertEqual(frappe.db.get_value("Blood Unit", a_pos.name, "status"), "Issued Out")
		bag = frappe.get_doc("Blood Unit", a_pos.name)
		bag.mark_transfused("Febrile", "حرارة 38.5")
		request.reload()
		self.assertEqual(request.status, "Transfused")
		self.assertTrue(frappe.db.exists("Comment", {"reference_name": request.name, "content": ("like", f"%{a_pos.name}%")}))

		# 60,000 for the packed cells and 2 x 15,000 for the two crossmatches
		lines = unbilled_blood(patient.name, company())
		self.assertEqual(sorted(l["service"] for l in lines), sorted([SUPPORT_ITEMS["blood_prbc_item"][0]] + [SUPPORT_ITEMS["crossmatch_item"][0]] * 2))
		invoice = bill(patient.name, lines)
		self.assertEqual(invoice.net_total, 60000 + 2 * 15000)
		self.assertEqual(frappe.db.get_value("Blood Unit", a_pos.name, "invoiced"), 1)
		self.assertEqual(unbilled_blood(patient.name, company()), [])

	def test_emergency_issue_uncrossmatched(self):
		patient = make_patient()
		frappe.db.set_value("Patient", patient.name, "blood_group", "B Negative")
		o_neg = unit("O Negative")
		request = frappe.get_doc(
			{"doctype": "Blood Request", "patient": patient.name, "urgency": "Emergency (uncrossmatched)"}
		).insert()
		request.select_units()
		request.issue()
		self.assertEqual(frappe.db.get_value("Blood Unit", o_neg.name, "status"), "Issued Out")

	def test_expiry_job_no_stock_and_report(self):
		old = unit("O Positive", "Platelets", days_ago=6)
		unit("O Positive", "Fresh Frozen Plasma")
		self.assertIn(old.name, expire_outdated_units())
		self.assertEqual(frappe.db.get_value("Blood Unit", old.name, "status"), "Expired")
		patient = make_patient()
		frappe.db.set_value("Patient", patient.name, "blood_group", "A Positive")
		request = frappe.get_doc({"doctype": "Blood Request", "patient": patient.name, "component": "Cryoprecipitate"}).insert()
		self.assertRaises(frappe.ValidationError, request.select_units)
		_columns, rows, _m, _c, _summary = blood_stock({})
		o_pos = next(r for r in rows if r["blood_group"] == frappe._("O Positive"))
		self.assertEqual(o_pos["fresh_frozen_plasma"], 1)
		self.assertEqual(o_pos["platelets"], 0)
