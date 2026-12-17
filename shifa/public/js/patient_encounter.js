// Imaging is ordered from its own table; the lab table offers lab tests and other observations.
frappe.ui.form.on("Patient Encounter", {
	setup(frm) {
		frm.set_query("observation_template", "shifa_imaging_prescription", () => ({
			filters: { observation_category: "Imaging" },
		}));
		frm.set_query("observation_template", "lab_test_prescription", () => ({
			filters: { observation_category: ["!=", "Imaging"] },
		}));
	},
	// An encounter opened from the Emergency Record is an emergency visit; the ED fee covers it.
	onload(frm) {
		if (frm.is_new() && frm.doc.emergency_record && !frm.doc.appointment_type) {
			frappe.db.exists("Appointment Type", "طوارئ").then((exists) => {
				if (exists && !frm.doc.appointment_type) frm.set_value("appointment_type", "طوارئ");
			});
		}
	},
	refresh(frm) {
		const grid = frm.fields_dict.shifa_imaging_prescription?.grid;
		if (!grid || grid.shifa_imaging_columns) return;
		grid.shifa_imaging_columns = true;
		// Both tables share the Lab Prescription docfields, so relabelling or requiring the exam
		// through the shared meta changed the lab table too ("Imaging Exam is required" on lab
		// rows). Give this grid its own copy of the exam column; the server requires the exam.
		const apply = grid._apply_column_disp_overrides;
		grid._apply_column_disp_overrides = function () {
			apply.call(this);
			this.docfields = this.docfields.map((df) =>
				df.fieldname === "observation_template"
					? Object.assign({}, df, { label: __("Imaging Exam"), in_list_view: 1 })
					: df,
			);
		};
		// only this grid: the lab table keeps its "Lab Test" column
		grid.set_column_disp_in_list_view("lab_test_code", false);
		grid.reset_grid();
	},
});

// The doctor fills the drug and the test; the form fills or drops the rest, so a save is never
// stopped by an empty row the doctor didn't notice or a drug code only the pharmacy knows.
const SHIFA_ROW_KEYS = {
	drug_prescription: ["medication", "drug_code"],
	lab_test_prescription: ["lab_test_code", "observation_template"],
	shifa_imaging_prescription: ["observation_template"],
	procedure_prescription: ["procedure"],
	therapies: ["therapy_type"],
};

function shifa_drop_empty_rows(frm) {
	for (const [table, keys] of Object.entries(SHIFA_ROW_KEYS)) {
		if (!frm.fields_dict[table]) continue;
		const rows = frm.doc[table] || [];
		const empty = rows.filter((row) => !keys.some((key) => row[key]));
		if (!empty.length) continue;
		frm.doc[table] = rows.filter((row) => !empty.includes(row));
		empty.forEach((row) => frappe.model.clear_doc(row.doctype, row.name));
		frm.doc[table].forEach((row, i) => (row.idx = i + 1));
		frm.refresh_field(table);
	}
}

async function shifa_fill_drug_code(cdt, cdn) {
	const row = locals[cdt][cdn];
	if (!row || !row.medication || row.drug_code) return;
	const r = await frappe.call({
		method: "shifa.overrides.medication.drug_code_for",
		args: { medication: row.medication },
	});
	if (r.message && !row.drug_code) await frappe.model.set_value(cdt, cdn, "drug_code", r.message);
}

frappe.ui.form.on("Patient Encounter", {
	async validate(frm) {
		shifa_drop_empty_rows(frm);
		for (const row of frm.doc.drug_prescription || []) {
			await shifa_fill_drug_code(row.doctype, row.name);
		}
	},
});

frappe.ui.form.on("Drug Prescription", {
	medication(frm, cdt, cdn) {
		// Healthcare fills the code only when the medication has exactly one "item" link; wait
		// for it, then fill it for medications it misses
		setTimeout(() => shifa_fill_drug_code(cdt, cdn), 1500);
		shifa_show_drug_alerts(frm);
	},
	drug_code(frm) {
		shifa_show_drug_alerts(frm);
	},
	drug_prescription_remove(frm) {
		shifa_show_drug_alerts(frm);
	},
});

// Allergy and interaction alerts while the doctor prescribes (shifa.pharmacy.safety). Saving
// checks again on the server, and an allergy or a major interaction needs the override.
function shifa_show_drug_alerts(frm) {
	const rows = (frm.doc.drug_prescription || [])
		.filter((row) => row.medication || row.drug_code)
		.map((row) => [row.medication || null, row.drug_code || null]);
	if (!frm.doc.patient || frm.doc.docstatus !== 0 || !rows.length) {
		frm.dashboard.clear_headline();
		return;
	}
	frappe
		.call({ method: "shifa.pharmacy.safety.get_alerts", args: { patient: frm.doc.patient, rows } })
		.then((r) => {
			const alerts = r.message || [];
			if (!alerts.length) return frm.dashboard.clear_headline();
			const blocking = alerts.some((a) => a.level === "block");
			const items = alerts.map((a) => `<li>${frappe.utils.escape_html(a.message)}</li>`).join("");
			frm.dashboard.set_headline_alert(
				`<b>${__("Drug Safety")}</b><ul class="mb-0">${items}</ul>`,
				blocking ? "red" : "orange"
			);
		});
}

frappe.ui.form.on("Patient Encounter", {
	refresh(frm) {
		shifa.add_document_buttons(frm, {
			patient: frm.doc.patient,
			patient_encounter: frm.doc.name,
			inpatient_record: frm.doc.inpatient_record || undefined,
			practitioner: frm.doc.practitioner,
		});
		if (!frm.is_new() && frm.doc.patient) {
			frappe.db.get_value("Patient", frm.doc.patient, ["sex", "dob"]).then(({ message }) =>
				shifa.add_specialty_buttons(frm, { patient: frm.doc.patient, encounter: frm.doc.name, ...(message || {}) })
			);
		}
		if (frm.doc.docstatus === 0 && (frm.doc.drug_prescription || []).length) shifa_show_drug_alerts(frm);
	},
});

// The AI assistant (Shifa Settings > External Connections): a case summary and a differential
// diagnosis the doctor reviews; nothing is added to the record without the doctor's choice.
frappe.ui.form.on("Patient Encounter", {
	refresh(frm) {
		if (!frappe.boot.shifa_ai_enabled || frm.is_new()) return;
		const group = __("AI Assistant");
		frm.add_custom_button(__("Case Summary"), () => shifa.ai_case_summary(frm), group);
		if (frm.doc.docstatus === 0) {
			frm.add_custom_button(__("Suggest Diagnoses"), () => shifa.ai_suggest_diagnoses(frm), group);
		}
	},
});

frappe.provide("shifa");

shifa.ai_review_warning = () =>
	`<div class="alert alert-warning small">${__("AI suggestions must be reviewed by the treating clinician before use.")}</div>`;

shifa.ai_case_summary = (frm) => {
	frappe
		.call({
			method: "shifa.connect.ai.case_summary",
			args: { encounter: frm.doc.name },
			freeze: true,
			freeze_message: __("Asking the AI assistant..."),
		})
		.then(({ message }) => {
			frm.reload_doc();
			const d = new frappe.ui.Dialog({
				title: __("AI Case Summary"),
				size: "large",
				fields: [{ fieldtype: "HTML", fieldname: "body" }],
			});
			d.fields_dict.body.$wrapper.html(shifa.ai_review_warning() + message);
			d.show();
		});
};

shifa.ai_suggest_diagnoses = (frm) => {
	const go = () =>
		frappe
			.call({
				method: "shifa.connect.ai.suggest_diagnoses",
				args: { encounter: frm.doc.name },
				freeze: true,
				freeze_message: __("Asking the AI assistant..."),
			})
			.then(({ message }) => show_ai_diagnoses(frm, message));
	if (frm.is_dirty()) frm.save().then(go);
	else go();
};

function show_ai_diagnoses(frm, data) {
	const esc = frappe.utils.escape_html;
	const labels = { high: __("High"), medium: __("Medium"), low: __("Low") };
	const rows = (data.suggestions || [])
		.map(
			(s, i) => `<tr>
				<td><input type="checkbox" data-index="${i}"></td>
				<td><strong>${esc(s.code || "")}</strong></td>
				<td>${esc(s.name || "")}${s.diagnosis ? "" : ` <span class="text-muted small">(${__("new")})</span>`}</td>
				<td>${labels[s.likelihood] || ""}</td>
				<td class="small">${esc(s.reasoning || "")}</td>
			</tr>`
		)
		.join("");
	const missing = (data.missing_information || []).map((m) => `<li>${esc(m)}</li>`).join("");
	const d = new frappe.ui.Dialog({
		title: __("AI Differential Diagnosis"),
		size: "extra-large",
		fields: [{ fieldtype: "HTML", fieldname: "body" }],
		primary_action_label: __("Add Selected Diagnoses"),
		primary_action() {
			const picks = [];
			d.$wrapper.find("input[data-index]:checked").each((_, el) => picks.push(data.suggestions[$(el).data("index")]));
			if (!picks.length) return frappe.msgprint(__("Select at least one diagnosis."));
			frappe.call("shifa.connect.ai.add_diagnoses", { encounter: frm.doc.name, picks }).then(({ message }) => {
				d.hide();
				frm.reload_doc();
				frappe.show_alert({ message: __("{0} diagnoses added", [message.length]), indicator: "green" });
			});
		},
	});
	d.fields_dict.body.$wrapper.html(
		shifa.ai_review_warning() +
			(rows
				? `<table class="table table-bordered"><thead><tr><th></th><th>${__("ICD-10")}</th><th>${__("Diagnosis")}</th><th>${__("Likelihood")}</th><th>${__("Reasoning")}</th></tr></thead><tbody>${rows}</tbody></table>`
				: `<p>${__("No suggestions.")}</p>`) +
			(missing ? `<p><strong>${__("Missing information")}</strong></p><ul>${missing}</ul>` : "") +
			`<p class="text-muted small"><em>${esc(data.note || "")}</em></p>`
	);
	d.show();
}
