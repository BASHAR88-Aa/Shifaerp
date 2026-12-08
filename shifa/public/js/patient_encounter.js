// Imaging is ordered from its own table; the lab table offers lab tests and other observations.
frappe.ui.form.on("Patient Encounter", {
	setup(frm) {
		frm.set_query("observation_template", "shifa_imaging_prescription", () => ({
			filters: { observation_category: "Imaging", disabled: 0 },
		}));
		frm.set_query("observation_template", "lab_test_prescription", () => ({
			filters: { observation_category: ["!=", "Imaging"], disabled: 0 },
		}));
	},
	refresh(frm) {
		const grid = frm.fields_dict.shifa_imaging_prescription?.grid;
		if (!grid || grid.shifa_imaging_columns) return;
		grid.shifa_imaging_columns = true;
		grid.update_docfield_property("observation_template", "label", __("Imaging Exam"));
		grid.update_docfield_property("observation_template", "reqd", 1);
		// only this grid: the lab table keeps its "Lab Test" column
		grid.set_column_disp_in_list_view("lab_test_code", false);
		grid.reset_grid();
	},
});
