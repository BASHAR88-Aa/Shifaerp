// The hourly ICU reading. MAP and the GCS total show as soon as their parts are typed; the
// critical check runs on saving.
frappe.ui.form.on("ICU Flowsheet", {
	refresh(frm) {
		if (frm.doc.is_critical) frm.dashboard.set_headline_alert(__("Critical values: {0}", [frm.doc.critical_reason]), "red");
	},
	systolic_bp: set_map,
	diastolic_bp: set_map,
	gcs_eye: set_gcs,
	gcs_verbal: set_gcs,
	gcs_motor: set_gcs,
});

function set_map(frm) {
	const { systolic_bp: s, diastolic_bp: d } = frm.doc;
	frm.set_value("mean_arterial_pressure", s && d ? Math.round((s + 2 * d) / 3) : 0);
}

function set_gcs(frm) {
	const parts = [frm.doc.gcs_eye, frm.doc.gcs_verbal, frm.doc.gcs_motor];
	frm.set_value("gcs_total", parts.every(Boolean) ? parts.reduce((a, b) => a + cint(b), 0) : 0);
}
