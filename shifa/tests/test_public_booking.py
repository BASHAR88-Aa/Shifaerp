"""Public booking without an account and cancelling from My Health, and video visits: free times from
the doctor's schedule, the same patient file for the same name and mobile, the anti-abuse rules, the
private Jitsi room and its link, the doctor's call times and the patient's Join button, with the
Odoo suite's test values."""

from datetime import timedelta

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, add_to_date, get_datetime, getdate, now_datetime, nowdate

from shifa.connect import booking, telemedicine, whatsapp
from shifa.connect.booking import book, booking_by_token, cancel_my_appointment, free_slots
from shifa.portal import create_portal_access, get_portal_data
from shifa.setup.connect import VIDEO_APPOINTMENT_TYPE, setup_connections
from shifa.setup.outpatient import APPOINTMENT_TYPES, setup_outpatient
from shifa.tests.test_portal import company, make_patient, random_mobile


def configure(**values):
	settings = frappe.get_single("Shifa Settings")
	settings.update(
		{
			"public_booking_enabled": 1,
			"booking_days_ahead": 14,
			"booking_auto_confirm": 1,
			"booking_max_per_mobile": 2,
			"booking_cancel_hours": 2,
			"video_server_url": "https://meet.jit.si",
			"video_room_prefix": "shifa",
			"video_join_minutes": 15,
			"whatsapp_enabled": 1,
			"whatsapp_test_mode": 1,
			**values,
		}
	)
	settings.flags.ignore_mandatory = True
	settings.save(ignore_permissions=True)


def make_doctor(video=False, day=None):
	department = "عيادة الحجز العام"
	if not frappe.db.exists("Medical Department", department):
		frappe.get_doc({"doctype": "Medical Department", "department": department}).insert(ignore_permissions=True)
	schedule = frappe.get_doc(
		{
			"doctype": "Practitioner Schedule",
			"schedule_name": f"دوام {frappe.generate_hash(length=6)}",
			"time_slots": [{"day": day.strftime("%A"), "from_time": "16:00:00", "to_time": "18:00:00"}],
		}
	).insert(ignore_permissions=True)
	return frappe.get_doc(
		{
			"doctype": "Healthcare Practitioner",
			"first_name": "حسن",
			"last_name": f"العام {frappe.generate_hash(length=4)}",
			"department": department,
			"status": "Active",
			"show_in_portal": 1,
			"shifa_offers_telemedicine": 1 if video else 0,
			"practitioner_schedules": [{"schedule": schedule.name}],
		}
	).insert(ignore_permissions=True)


class TestPublicBooking(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		setup_outpatient()
		setup_connections()
		cls.day = getdate(add_days(nowdate(), 3))
		cls.off_day = getdate(add_days(nowdate(), 4))

	def setUp(self):
		configure()
		self.doctor = make_doctor(day=self.day)  # a free diary for each test

	def tearDown(self):
		frappe.set_user("Administrator")

	def guest_book(self, time, full_name="علي حسين كاظم", mobile="0770 123 4567", **extra):
		frappe.set_user("Guest")
		try:
			return book(full_name, mobile, extra.pop("gender", "Male"), extra.pop("practitioner", self.doctor.name), str(self.day), time, **extra)
		finally:
			frappe.set_user("Administrator")

	def test_free_times_follow_the_schedule(self):
		slots = free_slots(self.doctor.name, self.day)
		self.assertEqual(list(slots)[:2], ["16:00", "16:15"])
		self.assertEqual(len(slots), 8)  # 16:00-18:00 in visits of 15 minutes
		self.assertEqual(slots["16:00"]["duration"], 15)
		self.assertFalse(free_slots(self.doctor.name, self.off_day))
		self.assertFalse(free_slots(self.doctor.name, add_days(nowdate(), -7)))
		days = booking.get_days(self.doctor.name)
		self.assertEqual([d["date"] for d in days], [str(self.day), str(add_days(self.day, 7))])  # 14 days open

	def test_booking_same_file_limits_and_taken_time(self):
		mobile = random_mobile()
		result = self.guest_book("16:00", mobile=mobile)
		appointment = frappe.get_doc("Patient Appointment", result["appointment"])
		self.assertEqual(appointment.status, "Confirmed")
		self.assertTrue(appointment.shifa_booked_online)
		self.assertEqual(str(appointment.appointment_time), "16:00:00")
		self.assertEqual(getdate(appointment.appointment_date), self.day)
		patient = frappe.get_doc("Patient", appointment.patient)
		self.assertEqual(patient.patient_name, "علي حسين كاظم")
		self.assertEqual(patient.mobile, mobile)
		self.assertEqual(booking_by_token(appointment.name, result["token"]).name, appointment.name)
		self.assertIsNone(booking_by_token(appointment.name, "wrong"))
		self.assertNotIn("16:00", free_slots(self.doctor.name, self.day))
		# the booking confirmation is queued for WhatsApp
		self.assertTrue(frappe.db.exists("WhatsApp Message", {"reference_name": appointment.name, "event": whatsapp.APPOINTMENT_BOOKED}))

		# the same person, the name spelled differently and the mobile written as +964: the same file
		again = self.guest_book("16:15", full_name="علي  حسين كاظم", mobile="+964" + mobile[1:])
		self.assertEqual(frappe.db.get_value("Patient Appointment", again["appointment"], "patient"), patient.name)
		# two upcoming online bookings per mobile
		self.assertRaises(frappe.ValidationError, self.guest_book, "16:30", mobile=mobile)
		# a taken time is refused for anyone
		self.assertRaises(frappe.ValidationError, self.guest_book, "16:00", full_name="شخص آخر تماماً", mobile=random_mobile())

	def test_bad_input_refused(self):
		self.assertRaises(frappe.ValidationError, self.guest_book, "16:45", full_name="علي", mobile=random_mobile())
		self.assertRaises(frappe.ValidationError, self.guest_book, "16:45", mobile="0880123")
		self.assertRaises(frappe.ValidationError, self.guest_book, "16:45", mobile=random_mobile(), gender="X")
		self.assertRaises(frappe.ValidationError, self.guest_book, "16:50", mobile=random_mobile())  # not a slot
		self.assertRaises(frappe.PermissionError, self.guest_book, "16:45", mobile=random_mobile(), website="http://spam")
		other = make_doctor(day=self.day)
		frappe.db.set_value("Healthcare Practitioner", other.name, "show_in_portal", 0)
		self.assertRaises(frappe.ValidationError, self.guest_book, "16:45", mobile=random_mobile(), practitioner=other.name)
		configure(public_booking_enabled=0)
		self.assertRaises(frappe.PermissionError, self.guest_book, "16:45", mobile=random_mobile())

	def test_patient_cancels_from_my_health(self):
		mobile = random_mobile()
		result = self.guest_book("17:00", mobile=mobile)
		patient = frappe.db.get_value("Patient Appointment", result["appointment"], "patient")
		user = create_portal_access(patient)["user"]
		stranger = create_portal_access(make_patient(random_mobile()).name)["user"]
		frappe.set_user(stranger)
		self.assertRaises(frappe.PermissionError, cancel_my_appointment, result["appointment"])
		frappe.set_user(user)
		data = get_portal_data()
		[upcoming] = [a for a in data.upcoming if a.name == result["appointment"]]
		self.assertTrue(upcoming.can_cancel)
		cancel_my_appointment(result["appointment"])
		frappe.set_user("Administrator")
		self.assertEqual(frappe.db.get_value("Patient Appointment", result["appointment"], "status"), "Cancelled")
		self.assertIn("17:00", free_slots(self.doctor.name, self.day))
		# too close to the time
		soon = frappe._dict(status="Confirmed", invoiced=0, appointment_date=nowdate(), appointment_time=(now_datetime() + timedelta(hours=1)).strftime("%H:%M:%S"))
		self.assertFalse(booking.can_cancel(soon))
		self.assertFalse(booking.can_cancel(frappe._dict(soon, appointment_date=add_days(nowdate(), 2), invoiced=1)))
		self.assertTrue(booking.can_cancel(frappe._dict(soon, appointment_date=add_days(nowdate(), 2))))


class TestTelemedicine(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		setup_outpatient()
		setup_connections()
		cls.day = getdate(add_days(nowdate(), 3))
		cls.doctor = make_doctor(video=True, day=cls.day)
		cls.plain_doctor = make_doctor(video=False, day=cls.day)

	def setUp(self):
		configure()

	slot = 0

	def appointment(self, start, practitioner=None, video=True, exact=False):
		if not exact:  # each at its own time: one doctor cannot have two at once
			TestTelemedicine.slot += 1
			start = add_to_date(start, minutes=20 * TestTelemedicine.slot)
		doc = frappe.get_doc(
			{
				"doctype": "Patient Appointment",
				"patient": make_patient(random_mobile()).name,
				"practitioner": practitioner or self.doctor.name,
				"appointment_type": VIDEO_APPOINTMENT_TYPE if video else APPOINTMENT_TYPES[0][0],
				"appointment_date": start.date(),
				"appointment_time": start.strftime("%H:%M:%S"),
				"duration": 15,
				"company": company(),
			}
		)
		doc.flags.ignore_mandatory = True
		return doc.insert(ignore_permissions=True)

	def test_private_room_and_link(self):
		visit = self.appointment(add_days(now_datetime(), 3))
		self.assertTrue(visit.shifa_video_visit)
		self.assertTrue(visit.shifa_video_url.startswith("https://meet.jit.si/shifa-"))
		self.assertGreater(len(visit.shifa_video_url.rsplit("/", 1)[1]), 20)
		other = self.appointment(add_days(now_datetime(), 3))
		self.assertNotEqual(visit.shifa_video_url, other.shifa_video_url)
		[message] = frappe.get_all("WhatsApp Message", filters={"reference_name": visit.name, "event": whatsapp.VIDEO_VISIT_LINK}, pluck="body")
		self.assertIn(visit.shifa_video_url, message)
		visit.save()  # saving again sends nothing more
		self.assertEqual(frappe.db.count("WhatsApp Message", {"reference_name": visit.name, "event": whatsapp.VIDEO_VISIT_LINK}), 1)
		self.assertFalse(telemedicine.can_join(visit), "too early to join")

		configure(video_server_url="https://video.example-hospital.iq/")
		self.assertTrue(self.appointment(add_days(now_datetime(), 3)).shifa_video_url.startswith("https://video.example-hospital.iq/shifa-"))
		normal = self.appointment(add_days(now_datetime(), 3), video=False)
		self.assertFalse(normal.shifa_video_visit)
		self.assertFalse(normal.shifa_video_url)
		self.assertRaises(frappe.ValidationError, self.appointment, add_days(now_datetime(), 3), self.plain_doctor.name)

	def test_doctor_call_and_patient_join(self):
		visit = self.appointment(add_to_date(now_datetime(), minutes=5), make_doctor(video=True, day=self.day).name, exact=True)
		self.assertTrue(telemedicine.can_join(visit))
		self.assertFalse(telemedicine.can_join(visit, now=add_to_date(get_datetime(visit.appointment_datetime), minutes=-30)))
		url = telemedicine.start_video_call(visit.name)
		self.assertEqual(url, visit.shifa_video_url)
		started = frappe.db.get_value("Patient Appointment", visit.name, "shifa_call_started")
		self.assertTrue(started)
		telemedicine.start_video_call(visit.name)  # the first start counts
		self.assertEqual(frappe.db.get_value("Patient Appointment", visit.name, "shifa_call_started"), started)
		telemedicine.end_video_call(visit.name)
		self.assertTrue(frappe.db.get_value("Patient Appointment", visit.name, "shifa_call_ended"))
		self.assertFalse(telemedicine.can_join(frappe.get_doc("Patient Appointment", visit.name)))
		normal = self.appointment(add_days(now_datetime(), 3), video=False)
		self.assertRaises(frappe.ValidationError, telemedicine.start_video_call, normal.name)

	def test_my_health_shows_join(self):
		visit = self.appointment(add_to_date(now_datetime(), minutes=10), make_doctor(video=True, day=self.day).name, exact=True)
		user = create_portal_access(visit.patient)["user"]
		frappe.set_user(user)
		try:
			[row] = [a for a in get_portal_data().upcoming if a.name == visit.name]
		finally:
			frappe.set_user("Administrator")
		self.assertTrue(row.can_join)
		self.assertEqual(row.shifa_video_url, visit.shifa_video_url)

	def test_public_booking_of_a_video_visit(self):
		doctor = make_doctor(video=True, day=self.day)
		frappe.set_user("Guest")
		try:
			result = book("زينب علي حسن", random_mobile(), "Female", doctor.name, str(self.day), "16:00", video=1)
			self.assertRaises(frappe.ValidationError, book, "زينب علي حسن", random_mobile(), "Female", self.plain_doctor.name, str(self.day), "16:00", video=1)
		finally:
			frappe.set_user("Administrator")
		visit = frappe.get_doc("Patient Appointment", result["appointment"])
		self.assertEqual(visit.appointment_type, VIDEO_APPOINTMENT_TYPE)
		self.assertTrue(visit.shifa_video_url)


class TestBookingPages(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		setup_outpatient()
		setup_connections()

	def test_book_page_and_confirmation(self):
		from shifa.tests.test_online_payment import render_page

		configure()
		day = getdate(add_days(nowdate(), 3))
		doctor = make_doctor(video=True, day=day)
		frappe.set_user("Guest")
		try:
			status, html = render_page("/book")
			self.assertEqual(status, 200)
			self.assertIn(doctor.practitioner_name, html)
			self.assertIn('id="website"', html)  # the field robots fill
			result = book("سارة محمد علي", random_mobile(), "Female", doctor.name, str(day), "16:00")
			status, html = render_page("/book", appointment=result["appointment"], token=result["token"])
			self.assertEqual(status, 200)
			self.assertIn(result["appointment"], html)
			self.assertEqual(render_page("/book", appointment=result["appointment"], token="wrong")[0], 404)
			configure(public_booking_enabled=0)
			self.assertEqual(render_page("/book")[0], 404)
		finally:
			frappe.set_user("Administrator")
		# My Health: the patient's appointment with its cancel button
		patient = frappe.db.get_value("Patient Appointment", result["appointment"], "patient")
		frappe.set_user(create_portal_access(patient)["user"])
		try:
			status, html = render_page("/my-health")
		finally:
			frappe.set_user("Administrator")
		self.assertEqual(status, 200)
		self.assertIn(f'data-name="{result["appointment"]}"', html)
