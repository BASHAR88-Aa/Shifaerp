// A new score starts from the last flowsheet readings (MAP, GCS, FiO2, ventilation, 24 h urine);
// the doctor adds the blood gas and the lab values. The scores are computed on saving.
frappe.ui.form.on("SOFA Score", {
	inpatient_record(frm) {
		fill_from_flowsheet(frm);
	},
	refresh(frm) {
		if (frm.is_new()) {
			// opened from the admission with the record already filled in
			if (!frm._shifa_filled) fill_from_flowsheet(frm);
			return;
		}
		const total = frm.doc.total_score || 0;
		frm.page.set_indicator(`SOFA ${total}`, total >= 11 ? "red" : total >= 7 ? "orange" : "green");
	},
});

function fill_from_flowsheet(frm) {
	if (!frm.is_new() || !frm.doc.inpatient_record) return;
	frm._shifa_filled = true;
	frappe.call("shifa.inpatient.icu.sofa_defaults", { inpatient_record: frm.doc.inpatient_record }).then(({ message }) => {
		for (const [field, value] of Object.entries(message || {})) {
			if (value !== null && value !== undefined) frm.set_value(field, value);
		}
	});
}
