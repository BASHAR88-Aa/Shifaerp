// The "New Patient" window that opens from a patient field (an appointment, an invoice): a
// compact card in the Shifa style instead of Healthcare's tall list of fields. The name the
// receptionist already typed in the patient field comes along, split into its parts, and a
// typed phone number lands in the mobile field.

frappe.provide("frappe.ui.form");

(() => {
	const Base = frappe.ui.form.PatientQuickEntryForm || frappe.ui.form.QuickEntryForm;
	const GENDERS = ["Male", "Female"];

	// "علي حسن محمد جاسم" -> first "علي", father "حسن", family "محمد جاسم".
	function split_name(text) {
		const words = (text || "").trim().split(/\s+/).filter(Boolean);
		return {
			first_name: words[0] || "",
			middle_name: words.length > 2 ? words[1] : "",
			last_name: words.length > 2 ? words.slice(2).join(" ") : words[1] || "",
		};
	}

	function years_ago(years) {
		const date = frappe.datetime.str_to_obj(frappe.datetime.get_today());
		date.setFullYear(date.getFullYear() - years);
		return frappe.datetime.obj_to_str(date);
	}

	function age_of(dob) {
		if (!dob) return null;
		const born = frappe.datetime.str_to_obj(dob);
		const today = new Date();
		let age = today.getFullYear() - born.getFullYear();
		const before_birthday =
			today.getMonth() < born.getMonth() ||
			(today.getMonth() === born.getMonth() && today.getDate() < born.getDate());
		if (before_birthday) age -= 1;
		return age >= 0 ? age : null;
	}

	frappe.ui.form.PatientQuickEntryForm = class ShifaPatientQuickEntryForm extends Base {
		constructor(...args) {
			super(...args);
			this.skip_redirect_on_error = true;
		}

		render_dialog() {
			const standard = this.get_standard_fields();
			const known = standard.map((df) => df.fieldname).filter(Boolean);
			// A site's own required fields come right after the name, as in Healthcare.
			// Not "Invite as User": a patient rarely gets a login, and it is ticked by default.
			const extra = (this.docfields || []).filter(
				(df) => !known.includes(df.fieldname) && df.fieldname !== "invite_user"
			);
			this.docfields = standard.slice(0, 3).concat(extra, standard.slice(3));
			this.size = "large";
			frappe.ui.form.QuickEntryForm.prototype.render_dialog.call(this);

			$(this.wrapper).addClass("shifa-quick-patient");
			this.fields_dict.dob?.datepicker?.update({ maxDate: new Date() });
			this.make_gender_buttons();
			this.prefill();
		}

		get_standard_fields() {
			const blood = frappe.meta.get_docfield("Patient", "blood_group");
			const has = (fieldname) => frappe.meta.has_field("Patient", fieldname);
			const fields = [
				{ label: __("First Name"), fieldname: "first_name", fieldtype: "Data", reqd: 1 },
				{ fieldtype: "Column Break" },
				{ label: __("Father's Name"), fieldname: "middle_name", fieldtype: "Data" },
				{ fieldtype: "Column Break" },
				{ label: __("Family Name"), fieldname: "last_name", fieldtype: "Data" },

				{ fieldtype: "Section Break" },
				{ label: __("Gender"), fieldname: "sex", fieldtype: "Link", options: "Gender", reqd: 1 },
				{ fieldname: "shifa_gender_buttons", fieldtype: "HTML" },
				{ fieldtype: "Column Break" },
				{ label: __("Mobile Number"), fieldname: "mobile", fieldtype: "Data", options: "Phone" },
				{ fieldtype: "Column Break" },
				// Lab normal ranges and children's doses depend on the age: one of the two is needed.
				{
					label: __("Birth Date"),
					fieldname: "dob",
					fieldtype: "Date",
					reqd: 1,
					description: __("Type the age in years if the exact date is not known."),
					change: () => this.dob_changed(),
				},
				// after the date, so Tab from the age does not open the calendar over the Save button
				{
					label: __("Age (years)"),
					fieldname: "shifa_age",
					fieldtype: "Int",
					non_negative: 1,
					change: () => this.age_changed(),
				},

				{ fieldtype: "Section Break", label: __("More Details"), collapsible: 1 },
			];
			if (has("shifa_national_id")) {
				fields.push({ label: __("National ID Number"), fieldname: "shifa_national_id", fieldtype: "Data" });
			}
			fields.push(
				{ label: __("Identification Number (UID)"), fieldname: "uid", fieldtype: "Data" },
				{ fieldtype: "Column Break" },
				{ label: __("Blood Group"), fieldname: "blood_group", fieldtype: "Select", options: blood?.options },
				{ label: __("Email Id"), fieldname: "email", fieldtype: "Data", options: "Email" },
				{ fieldtype: "Column Break" }
			);
			if (has("shifa_governorate")) {
				const gov = frappe.meta.get_docfield("Patient", "shifa_governorate");
				fields.push({
					label: __("Governorate"),
					fieldname: "shifa_governorate",
					fieldtype: "Select",
					options: gov?.options,
				});
			}
			fields.push({ label: __("City"), fieldname: "city", fieldtype: "Data" });
			fields.push(
				{ fieldtype: "Section Break", label: __("Primary Address"), collapsible: 1 },
				{ label: __("Address Line 1"), fieldname: "address_line1", fieldtype: "Data" },
				{ fieldtype: "Column Break" },
				{ label: __("Address Line 2"), fieldname: "address_line2", fieldtype: "Data" },
				{ fieldtype: "Column Break" },
				{ label: __("Country"), fieldname: "country", fieldtype: "Link", options: "Country" }
			);
			return fields;
		}

		make_gender_buttons() {
			const field = this.fields_dict.shifa_gender_buttons;
			if (!field) return;
			const $group = $('<div class="shifa-choice" role="radiogroup"></div>').appendTo(field.$wrapper.empty());
			for (const gender of GENDERS) {
				$(`<button type="button" class="shifa-choice-btn" role="radio"></button>`)
					.attr("data-value", gender)
					.text(__(gender))
					.on("click", () => this.set_value("sex", gender))
					.appendTo($group);
			}
			this.fields_dict.sex.$wrapper.addClass("shifa-gender-link");
			const sync = () => {
				const value = this.get_value("sex");
				$group.find(".shifa-choice-btn").each((_, btn) => {
					const on = btn.dataset.value === value;
					btn.classList.toggle("active", on);
					btn.setAttribute("aria-checked", on ? "true" : "false");
				});
			};
			this.fields_dict.sex.df.onchange = sync;
			sync();
		}

		// What was typed in the patient field: a phone number goes to mobile, a name to the name fields.
		prefill() {
			const typed = (this.doc.patient_name || "").trim();
			if (!typed || this.get_value("first_name")) return;
			if (/^\+?[\d\s-]{6,}$/.test(typed)) {
				this.set_value("mobile", typed.replace(/[\s-]/g, ""));
			} else {
				this.set_values(split_name(typed));
			}
			this.doc.patient_name = "";
		}

		age_changed() {
			if (this._syncing) return;
			const age = this.get_value("shifa_age");
			if (age === null || age === undefined || age === "") return;
			this._syncing = true;
			this.set_value("dob", years_ago(cint(age))).then(() => (this._syncing = false));
		}

		dob_changed() {
			if (this._syncing) return;
			const age = age_of(this.get_value("dob"));
			if (age === null) return;
			this._syncing = true;
			this.set_value("shifa_age", age).then(() => (this._syncing = false));
		}

		// After saving from a department screen's "New Patient" (not from a patient field),
		// offer the next step at the desk instead of leaving the receptionist where they were.
		process_after_insert(r) {
			const from_workspace = frappe.get_route()[0] === "Workspaces";
			if (frappe._from_link || (this.after_insert && !from_workspace)) return super.process_after_insert(r);
			frappe.model.clear_doc(this.doc.doctype, this.doc.name);
			this.doc = r.message;
			const patient = this.doc;
			const d = new frappe.ui.Dialog({
				title: __("Patient file saved"),
				fields: [
					{
						fieldtype: "HTML",
						options: `<p style="font-size:15px"><b>${frappe.utils.escape_html(patient.patient_name)}</b><br>
							${__("File Number")}: <b dir="ltr">${frappe.utils.escape_html(patient.shifa_file_number || patient.name)}</b></p>`,
					},
				],
				primary_action_label: __("Book Appointment"),
				primary_action() {
					d.hide();
					frappe.new_doc("Patient Appointment", { patient: patient.name });
				},
				secondary_action_label: __("Open Patient File"),
				secondary_action() {
					d.hide();
					frappe.set_route("Form", "Patient", patient.name);
				},
			});
			d.show();
			if (cur_list?.doctype === "Patient") cur_list.refresh();
		}

		update_doc(values) {
			const doc = super.update_doc(values);
			delete this.dialog.doc.shifa_age;
			delete this.dialog.doc.shifa_gender_buttons;
			return doc;
		}
	};
})();
