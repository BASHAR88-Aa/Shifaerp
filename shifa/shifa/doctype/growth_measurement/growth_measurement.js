// A child's measurement: the z-scores and the assessment are worked out on saving, and the WHO
// growth charts with all the child's measurements show below.
frappe.ui.form.on("Growth Measurement", {
	refresh(frm) {
		if (frm.doc.is_abnormal) frm.dashboard.set_headline_alert(frappe.utils.escape_html(frm.doc.assessment), "red");
		const charts = frm.doc.__onload && frm.doc.__onload.growth_charts;
		const field = frm.get_field("growth_chart");
		if (field) field.$wrapper.html(charts ? shifa.growth_chart_html(charts) : "");
	},
	weight: set_bmi,
	height: set_bmi,
});

function set_bmi(frm) {
	const { weight, height } = frm.doc;
	frm.set_value("bmi", weight && height ? weight / Math.pow(height / 100, 2) : 0);
}
