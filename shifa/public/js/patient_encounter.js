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
	},
});
