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
	},

	title_html(frm, head) {
		const esc = frappe.utils.escape_html;
		const doc = frm.doc;
		const is_new = doc.__islocal;
		const title = (!is_new && (doc[head.title] || frm.get_title())) || __("New {0}", [__(frm.doctype)]);
		const subtitle = is_new ? __(frm.doctype) : `${__(frm.doctype)} · ${doc.name}`;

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
