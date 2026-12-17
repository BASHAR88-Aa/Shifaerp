// Eye examination: a high pressure shows red; the patient's previous examinations are listed at the
// bottom; "Glasses Prescription" prints the Arabic prescription.
frappe.ui.form.on("Eye Examination", {
	refresh(frm) {
		if (frm.doc.high_iop) frm.dashboard.set_headline_alert(__("High IOP: consider glaucoma work-up"), "red");
		shifa.eye_history(frm);
		if (frm.is_new()) return;
		frm.add_custom_button(__("Glasses Prescription"), () => {
			const params = new URLSearchParams({ doctype: frm.doctype, name: frm.doc.name, format: "Shifa Glasses Prescription", no_letterhead: 0 });
			window.open(`/printview?${params}`, "_blank");
		}).addClass("btn-primary");
		frm.add_custom_button(__("Eye Examinations"), () => frappe.set_route("List", "Eye Examination", { patient: frm.doc.patient }));
	},
	iop_od: (frm) => shifa.eye_iop(frm),
	iop_os: (frm) => shifa.eye_iop(frm),
});

shifa.eye_iop = function (frm) {
	const high = flt(frm.doc.iop_od) > 21 || flt(frm.doc.iop_os) > 21;
	frm.set_value("high_iop", high ? 1 : 0);
	if (high) frappe.show_alert({ message: __("High IOP: consider glaucoma work-up"), indicator: "red" });
};

shifa.eye_history = function (frm) {
	const rows = (frm.doc.__onload || {}).history || [];
	const wrapper = frm.fields_dict.history_html.$wrapper;
	if (!rows.length) return wrapper.html(`<p class="text-muted">${__("No previous examinations")}</p>`);
	const esc = frappe.utils.escape_html;
	const body = rows
		.map(
			(r) => `<tr${r.high_iop ? ' class="text-danger"' : ""}>
			<td><a href="/app/eye-examination/${encodeURIComponent(r.name)}">${frappe.datetime.str_to_user(r.exam_date)}</a></td>
			<td>${esc(r.va_best_od || "")} / ${esc(r.va_best_os || "")}</td>
			<td dir="ltr">${esc(r.rx_od)}</td><td dir="ltr">${esc(r.rx_os)}</td>
			<td>${r.iop_od || ""} / ${r.iop_os || ""}</td>
			<td>${r.cup_disc_od || ""} / ${r.cup_disc_os || ""}</td>
			<td>${esc(r.diagnosis || "")}</td><td>${esc(r.practitioner_name || "")}</td></tr>`
		)
		.join("");
	wrapper.html(`<table class="table table-bordered table-sm small"><thead><tr>
		<th>${__("Date")}</th><th>${__("Best Corrected VA")} (OD / OS)</th><th>OD</th><th>OS</th>
		<th>${__("IOP (mmHg)")} (OD / OS)</th><th>${__("C/D Ratio")}</th><th>${__("Diagnosis")}</th><th>${__("Ophthalmologist")}</th>
		</tr></thead><tbody>${body}</tbody></table>`);
};
