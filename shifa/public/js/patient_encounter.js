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
