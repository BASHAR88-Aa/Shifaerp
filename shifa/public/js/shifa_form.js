// Hospital records open with a header card above the sheet, the way a record opens in Odoo:
// the patient's name large with an avatar, a few key facts as chips, and the record's stage
// as a row of steps. The fields below are Frappe's own form, restyled in shifa.css.

// The stages a record moves through, in order. Off-track statuses (cancelled, no show) show as
// one red step after the last.
const SHIFA_STAGES = {
	"Patient Appointment": {
		stages: ["Scheduled", "Confirmed", "Checked In", "Checked Out", "Closed"],
		same_as: { Open: "Scheduled" },
	},
	"Lab Test": { stages: ["Draft", "Completed", "Approved"] },
	"Sample Collection": { stages: ["Pending", "Partly Collected", "Collected"] },
	"Patient Encounter": { stages: ["Open", "Ordered", "Completed"] },
	"Inpatient Record": { stages: ["Admission Scheduled", "Admitted", "Discharge Scheduled", "Discharged"] },
	"Emergency Record": { stages: ["Registered", "Triaged", "In Treatment", "Awaiting Disposition", "Closed"] },
};

// Who the record is about, and the facts shown under the name. Fields a site does not have are skipped.
const SHIFA_HEADS = {
	Patient: { title: "patient_name", facts: ["shifa_file_number", "sex", "dob", "mobile", "shifa_payer_contract"] },
	"Patient Appointment": {
		title: "patient_name",
		facts: ["practitioner_name", "department", "appointment_date", "appointment_time"],
	},
	"Patient Encounter": { title: "patient_name", facts: ["practitioner_name", "medical_department", "encounter_date"] },
	"Lab Test": { title: "patient_name", facts: ["lab_test_name", "practitioner_name", "result_date"] },
	"Sample Collection": { title: "patient_name", facts: ["sample", "collected_time"] },
	"Inpatient Record": { title: "patient_name", facts: ["primary_practitioner", "medical_department", "admitted_datetime"] },
	"Emergency Record": { title: "patient_name", facts: ["arrival_datetime", "practitioner_name"] },
	"Vital Signs": { title: "patient_name", facts: ["signs_date", "signs_time"] },
	"Healthcare Practitioner": { title: "practitioner_name", facts: ["department", "mobile_phone"] },
	"Nursing Task": { title: "patient_name", facts: ["activity", "requested_start_time"] },
	Observation: { title: "patient_name", facts: ["observation_template", "practitioner_name"] },
	"Medication Request": { title: "patient_name", facts: ["medication", "practitioner_name"] },
	"Service Request": { title: "patient_name", facts: ["template_dn", "practitioner_name"] },
};

function doc_title(frm) {
	const head = SHIFA_HEADS[frm.doctype];
	return head && (frm.doc[head.title] || "").toString().trim();
}

window.shifa_form_head = {
	stages: SHIFA_STAGES,
	heads: SHIFA_HEADS,

	render(frm) {
		const head = SHIFA_HEADS[frm.doctype];
		if (!head || !frm.layout || !frm.layout.wrapper) return;
		const $layout = $(frm.layout.wrapper);
		let $head = $layout.children(".shifa-form-head");
		if (!$head.length) $head = $('<div class="shifa-form-head"></div>').prependTo($layout);
		$head.html(this.title_html(frm, head) + this.stages_html(frm));
		// Frappe titles the tab "name - record ID"; for a patient the ID may be an old name.
		if (frm.doctype === "Patient" && !frm.is_new() && !frm.in_dialog && doc_title(frm)) {
			frappe.utils.set_title(doc_title(frm));
		}
	},

	title_html(frm, head) {
		const esc = frappe.utils.escape_html;
		const doc = frm.doc;
		const is_new = doc.__islocal;
		const title = (!is_new && (doc[head.title] || frm.get_title())) || __("New {0}", [__(frm.doctype)]);
		// A patient's record ID can be the name the file was first opened under, which stays put when
		// the name is corrected, so a patient is labelled by file number instead.
		const ref = doc.shifa_file_number || (frm.doctype === "Patient" ? "" : doc.name);
		const subtitle = is_new || !ref ? __(frm.doctype) : `${__(frm.doctype)} · ${ref}`;

		const image = frm.meta.image_field && doc[frm.meta.image_field];
		const avatar = image
			? `<img src="${esc(image)}" alt="">`
			: is_new
			? frappe.utils.icon("plus", "lg")
			: `<span>${esc(frappe.get_abbr(title, 2))}</span>`;

		const facts = is_new
			? []
			: (head.facts || [])
					.map((fieldname) => {
						const df = frappe.meta.get_docfield(frm.doctype, fieldname, doc.name);
						if (!df || doc[fieldname] == null || doc[fieldname] === "") return "";
						const value = frappe.format(doc[fieldname], df, { only_value: true, inline: true }, doc);
						return `<span class="shifa-fact" title="${esc(__(df.label))}"><span class="shifa-fact-label">${esc(
							__(df.label)
						)}</span> ${value}</span>`;
					})
					.filter(Boolean);

		return `<div class="shifa-head-main">
				<div class="shifa-head-avatar">${avatar}</div>
				<div class="shifa-head-text">
					<div class="shifa-head-sub">${esc(subtitle)}</div>
					<div class="shifa-head-title">${esc(title)}</div>
					${facts.length ? `<div class="shifa-head-facts">${facts.join("")}</div>` : ""}
				</div>
			</div>`;
	},

	stages_html(frm) {
		const flow = SHIFA_STAGES[frm.doctype];
		if (!flow || !frappe.meta.has_field(frm.doctype, "status")) return "";
		const esc = frappe.utils.escape_html;
		const raw = frm.doc.status || flow.stages[0];
		const status = (flow.same_as && flow.same_as[raw]) || raw;
		const at = flow.stages.indexOf(status);
		const steps = flow.stages.map((stage, i) => {
			const state = at < 0 ? "" : i < at ? "done" : i === at ? "current" : "";
			return `<li class="shifa-step ${state}">${esc(__(stage))}</li>`;
		});
		if (at < 0) steps.push(`<li class="shifa-step off">${esc(__(raw))}</li>`);
		return `<ol class="shifa-stages" aria-label="${esc(__("Status"))}">${steps.join("")}</ol>`;
	},
};

frappe.ui.form.on("*", {
	refresh(frm) {
		window.shifa_form_head.render(frm);
	},
	status(frm) {
		window.shifa_form_head.render(frm);
	},
	after_save(frm) {
		window.shifa_form_head.render(frm);
	},
});

// Every form gets the buttons an Odoo record has at its top: Back to where you came from,
// Discard for a new or changed record, and Save whenever there is something to save. Frappe
// draws a back button only on a phone (shifa.css shows it everywhere on a form), and some
// forms hide their Save until they are ready (a new Patient Appointment shows "Check
// Availability" once the type and patient are in); our Save then says what is still missing.
window.shifa_form_actions = {
	render(frm) {
		const page = frm.page;
		if (!page || !page.page_actions || !frm.doc) return;
		let $bar = page.page_actions.children(".shifa-form-actions");
		if (!$bar.length) {
			$bar = $(`<div class="shifa-form-actions">
					<button type="button" class="btn btn-default btn-sm shifa-discard">${frappe.utils.icon("x", "sm")}<span>${__(
						"Discard"
					)}</span></button>
					<button type="button" class="btn btn-primary btn-sm shifa-save">${frappe.utils.icon("check", "sm")}<span>${__(
						"Save"
					)}</span></button>
				</div>`);
			page.page_actions.find(".standard-actions").before($bar);
			$bar.on("click", ".shifa-discard", () => this.discard(frm));
			$bar.on("click", ".shifa-save", () => this.save(frm));
			// Frappe swaps its primary action in and out without a form event.
			new MutationObserver(() => this.update(frm)).observe(page.btn_primary[0], {
				attributes: true,
				attributeFilter: ["class"],
			});
			frm.$wrapper.on("dirty", () => this.update(frm));
		}
		this.update(frm);
	},

	update(frm) {
		const $bar = frm.page.page_actions.children(".shifa-form-actions");
		if (!$bar.length || !frm.doc) return;
		const draft = !frm.doc.docstatus && !frm.meta.issingle;
		const changed = draft && (frm.is_new() || frm.is_dirty());
		const primary_shown = !frm.page.btn_primary.hasClass("hide") && frm.page.btn_primary.is(":visible");
		$bar.find(".shifa-discard").toggle(!!changed);
		$bar.find(".shifa-save").toggle(!!changed && !primary_shown && frm.perm?.[0]?.write !== 0);
	},

	discard(frm) {
		const leave = () => {
			const doctype = frm.doctype;
			if (frm.is_new()) {
				const name = frm.docname;
				frappe.set_route("List", doctype);
				frappe.model.remove_from_locals(doctype, name);
			} else {
				frm.reload_doc();
			}
		};
		if (frm.is_new() && !frm.is_dirty()) return leave();
		frappe.confirm(__("Discard the changes to this record?"), leave);
	},

	save(frm) {
		if (!frm.save_disabled) return frm.save();
		// The form saves through its own button once it is ready: point at what it still needs.
		const missing = (frm.meta.fields || []).filter(
			(df) => df.reqd && !frm.doc[df.fieldname] && frm.fields_dict[df.fieldname]?.disp_status === "Write"
		);
		const labels = missing.map((df) => __(df.label)).join("، ");
		frappe.show_alert(
			{
				message: labels
					? __("Fill in {0} first", [labels])
					: __("Fill in the record first, then use the button above"),
				indicator: "orange",
			},
			6
		);
		if (missing.length) frm.scroll_to_field(missing[0].fieldname);
	},
};

frappe.ui.form.on("*", {
	refresh(frm) {
		window.shifa_form_actions.render(frm);
	},
	after_save(frm) {
		window.shifa_form_actions.update(frm);
	},
});

// Back on a form. Frappe's goes one step back in the browser, but saving or changing the status
// re-routes the form, so that step was often the same record and Back seemed to do nothing.
// Back now goes to the last page that is not this record, or else to the record's list, which
// opens on its board where there is one (the Appointments Board for appointments).
document.addEventListener(
	"click",
	(event) => {
		if (!event.target.closest?.(".page-head .page-back-button")) return;
		const route = frappe.get_route() || [];
		if (route[0] !== "Form") return;
		event.preventDefault();
		event.stopImmediatePropagation();
		frappe.set_route(...shifa_back_route(route));
	},
	true
);

function shifa_back_route([, doctype, name]) {
	const history = frappe.route_history || [];
	for (let i = history.length - 1; i >= 0; i--) {
		const prev = history[i] || [];
		const same_record = prev[0] === "Form" && prev[1] === doctype && (prev[2] === name || !prev[2]);
		const new_record = prev[0] === "Form" && prev[1] === doctype && String(prev[2] || "").startsWith("new-");
		if (prev.length && !same_record && !new_record) return prev;
	}
	return ["List", doctype];
}

// Clearance before discharge: the patient's balance on the inpatient and emergency records, and
// "Leave With Balance" only for a manager (shifa.accounts.clearance).
frappe.provide("shifa");
shifa.CLEARANCE_MANAGERS = ["System Manager", "Accounts Manager", "Healthcare Administrator"];
shifa.show_clearance = function (frm, open_statuses) {
	const manager = shifa.CLEARANCE_MANAGERS.some((role) => frappe.user.has_role(role));
	frm.set_df_property("shifa_leave_with_balance", "read_only", manager ? 0 : 1);
	if (frm.is_new() || !frm.doc.patient || !open_statuses.includes(frm.doc.status)) return;
	frappe
		.call("shifa.accounts.clearance.get_balance", { patient: frm.doc.patient, company: frm.doc.company })
		.then((r) => {
			const owed = r.message || 0;
			const amount = format_currency(Math.abs(owed), frappe.defaults.get_default("currency"), 0);
			if (owed > 0) {
				frm.dashboard.set_headline_alert(__("The patient owes {0}: settle at the cashier before discharge.", [amount]), "red");
			} else {
				frm.dashboard.set_headline_alert(
					owed < 0 ? __("Account settled, {0} paid in advance.", [amount]) : __("Account settled."),
					"green"
				);
			}
		});
};

// "Documents" buttons on the patient, encounter and admission: a consent form or a medical
// certificate for this patient, filled with the visit it is made from.
shifa.add_document_buttons = function (frm, values) {
	if (frm.is_new() || !values.patient) return;
	const group = __("Documents");
	if (frappe.model.can_create("Patient Consent")) {
		frm.add_custom_button(__("Consent Form"), () => frappe.new_doc("Patient Consent", values), group);
	}
	if (frappe.model.can_create("Medical Certificate")) {
		frm.add_custom_button(__("Medical Certificate"), () => frappe.new_doc("Medical Certificate", values), group);
	}
	const lists = [
		["Patient Consent", __("Consents")],
		["Medical Certificate", __("Medical Certificates")],
	];
	for (const [doctype, label] of lists) {
		if (frappe.model.can_read(doctype)) {
			frm.add_custom_button(label, () => frappe.set_route("List", doctype, { patient: values.patient }), group);
		}
	}
};

// A deposit (سلفة) in dinars or dollars: on an admission, or for a clinic patient without one. The
// same dialog pays an advance back (title "Refund to Patient").
shifa.collect_deposit = function (method, args, on_done, title) {
	const dialog = new frappe.ui.Dialog({
		title: title || __("Collect Deposit"),
		fields: [
			{
				fieldname: "mode_of_payment",
				fieldtype: "Link",
				options: "Mode of Payment",
				label: __("Mode of Payment"),
				default: "Cash",
				reqd: 1,
				description: __("Choose the dollar cash box to take dollars; they are converted at today's rate."),
			},
			{ fieldname: "amount", fieldtype: "Float", label: __("Amount (in the cash box currency)"), reqd: 1 },
			{ fieldname: "reference_no", fieldtype: "Data", label: __("Receipt No.") },
		],
		primary_action_label: title ? __("Pay") : __("Collect"),
		primary_action(values) {
			frappe.call(method, { ...args, ...values }).then((r) => {
				dialog.hide();
				const done = title ? __("Payment {0} recorded", [r.message]) : __("Deposit {0} recorded", [r.message]);
				frappe.show_alert({ message: done, indicator: "green" });
				if (on_done) on_done(r.message);
			});
		},
	});
	dialog.show();
};

// "Specialty Clinics" buttons on the patient and the encounter: the pregnancy file for a woman, the
// growth chart, milestones and vaccinations for a child (under 18).
shifa.add_specialty_buttons = function (frm, values) {
	if (frm.is_new() || !values.patient) return;
	const group = __("Specialty Clinics");
	const years = values.dob ? frappe.datetime.get_diff(frappe.datetime.get_today(), values.dob) / 365.25 : null;
	if (values.sex === "Female" && (years === null || years >= 10) && frappe.model.can_read("Pregnancy")) {
		if (values.encounter && frappe.model.can_write("Pregnancy")) {
			frm.add_custom_button(__("Antenatal Visit"), () =>
				frappe.call("shifa.specialty.obstetrics.antenatal_visit", { encounter: values.encounter }).then(({ message }) => {
					if (message.new) frappe.new_doc("Pregnancy", { patient: message.patient, practitioner: message.practitioner });
					else frappe.set_route("Form", "Pregnancy", message.pregnancy);
				}),
				group
			);
		}
		frm.add_custom_button(__("Pregnancies"), () => frappe.set_route("List", "Pregnancy", { patient: values.patient }), group);
	}
	shifa.add_clinic_buttons(frm, values, group);
	if (years === null || years >= 18) return;
	if (frappe.model.can_read("Growth Measurement")) {
		frm.add_custom_button(__("Growth Chart"), () => shifa.show_growth_charts(values.patient), group);
		if (values.encounter && frappe.model.can_create("Growth Measurement")) {
			frm.add_custom_button(__("Growth Measurement"), () =>
				frappe.call("shifa.specialty.pediatrics.growth_from_encounter", { encounter: values.encounter }).then(({ message }) => {
					if (message.name) frappe.set_route("Form", "Growth Measurement", message.name);
					else frappe.new_doc("Growth Measurement", message.new);
				}),
				group
			);
		} else {
			frm.add_custom_button(__("Growth Measurements"), () => frappe.set_route("List", "Growth Measurement", { patient: values.patient }), group);
		}
	}
	if (frappe.model.can_write("Milestone Checklist")) {
		frm.add_custom_button(__("Developmental Milestones"), () =>
			frappe.call("shifa.specialty.pediatrics.milestone_checklist", { patient: values.patient }).then(({ message }) =>
				frappe.set_route("Form", "Milestone Checklist", message)
			),
			group
		);
	}
	if (frappe.model.can_read("Vaccination")) {
		frm.add_custom_button(__("Vaccinations"), () => frappe.set_route("List", "Vaccination", { patient: values.patient }), group);
		if (frappe.model.can_create("Vaccination")) {
			frm.add_custom_button(__("Generate Vaccination Plan"), () =>
				frappe.call("shifa.specialty.vaccination.generate_plan", { patient: values.patient }).then(({ message }) => {
					frappe.show_alert({ message: __("{0} doses planned", [(message || []).length]), indicator: "green" });
					frappe.set_route("List", "Vaccination", { patient: values.patient });
				}),
				group
			);
			frm.add_custom_button(__("Past Doses Given Elsewhere"), () =>
				frappe.confirm(__("Record all overdue doses as already given in another health centre?"), () =>
					frappe.call("shifa.specialty.vaccination.mark_past_doses_given", { patient: values.patient }).then(({ message }) =>
						frappe.show_alert({ message: __("{0} past doses recorded as given elsewhere.", [message]), indicator: "green" })
					)
				),
				group
			);
		}
		frm.add_custom_button(__("Print Vaccination Card"), () => shifa.print_vaccination_card(values.patient), group);
	}
};

// Dental, eye, physiotherapy and dialysis buttons, for any age.
shifa.add_clinic_buttons = function (frm, values, group) {
	const { patient, encounter } = values;
	if (frappe.model.can_read("Dental Chart")) {
		frm.add_custom_button(__("Dental Chart"), () =>
			frappe.call("shifa.specialty.dental.open_chart", { patient, encounter }).then(({ message }) => frappe.set_route("Form", "Dental Chart", message)),
			group
		);
	}
	if (frappe.model.can_read("Dental Treatment Plan")) {
		frm.add_custom_button(__("Dental Treatment Plan"), () => shifa.dental_plan(patient, encounter), group);
	}
	if (frappe.model.can_read("Eye Examination")) {
		if (encounter && frappe.model.can_create("Eye Examination")) {
			frm.add_custom_button(__("Eye Examination"), () =>
				frappe.call("shifa.specialty.ophthalmology.open_exam", { encounter }).then(({ message }) => {
					if (message.name) frappe.set_route("Form", "Eye Examination", message.name);
					else frappe.new_doc("Eye Examination", message.new);
				}),
				group
			);
		}
		frm.add_custom_button(__("Eye Examinations"), () => frappe.set_route("List", "Eye Examination", { patient }), group);
	}
	if (frappe.model.can_read("Therapy Plan")) {
		frm.add_custom_button(__("Physiotherapy Plans"), () => frappe.set_route("List", "Therapy Plan", { patient }), group);
		if (encounter && frappe.model.can_create("Therapy Plan")) {
			frm.add_custom_button(__("New Physiotherapy Plan"), () =>
				frappe.new_doc("Therapy Plan", { patient, practitioner: frm.doc.practitioner, company: frm.doc.company, start_date: frappe.datetime.get_today() }),
				group
			);
		}
	}
	if (frappe.model.can_read("Dialysis Patient")) {
		frm.add_custom_button(__("Dialysis Profile"), () =>
			frappe.call("shifa.specialty.dialysis.open_profile", { patient }).then(({ message }) => {
				if (message.name) frappe.set_route("Form", "Dialysis Patient", message.name);
				else frappe.new_doc("Dialysis Patient", message.new);
			}),
			group
		);
	}
	if (frappe.model.can_read("Dialysis Session")) {
		frm.add_custom_button(__("Dialysis Sessions"), () => frappe.set_route("List", "Dialysis Session", { patient }), group);
	}
};

shifa.dental_plan = function (patient, encounter) {
	frappe.call("shifa.specialty.dental.open_plan", { patient, encounter }).then(({ message }) => {
		if (message.name) frappe.set_route("Form", "Dental Treatment Plan", message.name);
		else frappe.new_doc("Dental Treatment Plan", message.new);
	});
};

shifa.print_vaccination_card = function (patient) {
	const params = new URLSearchParams({ doctype: "Patient", name: patient, format: "Shifa Vaccination Card", no_letterhead: 0 });
	window.open(`/printview?${params}`, "_blank");
};

// The WHO charts (weight, length/height and head circumference for age) as drawn by the server.
shifa.growth_chart_html = function (charts) {
	return `<div class="d-flex flex-wrap" style="gap: 12px">${["wfa", "lhfa", "hcfa"]
		.map((key) => `<div style="flex: 1 1 360px">${charts[key] || ""}</div>`)
		.join("")}</div>`;
};

shifa.show_growth_charts = function (patient) {
	frappe.call("shifa.specialty.pediatrics.growth_charts", { patient }).then(({ message }) => {
		const esc = frappe.utils.escape_html;
		const head = message.count
			? `<p class="${message.is_abnormal ? "text-danger" : "text-success"}"><b>${__("Last assessment:")}</b> ${esc(message.assessment || "")}</p>`
			: `<p class="text-muted">${__("No growth measurements yet")}</p>`;
		const d = new frappe.ui.Dialog({
			title: __("Growth Chart"),
			size: "extra-large",
			fields: [{ fieldtype: "HTML", options: head + shifa.growth_chart_html(message.charts) }],
			primary_action_label: __("Growth Measurements"),
			primary_action() {
				d.hide();
				frappe.set_route("List", "Growth Measurement", { patient });
			},
		});
		d.show();
	});
};
