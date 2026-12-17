// Load Admitted Patients (again until prepared), Prepared, Confirm Delivery for a ward, and the sheet's print.
frappe.ui.form.on("Meal Sheet", {
	refresh(frm) {
		if (frm.doc.npo_count) frm.dashboard.set_headline_alert(__("NPO: {0}", [frm.doc.npo_count]), "orange");
		if (frm.is_new()) return;
		const run = (method, args) => (frm.is_dirty() ? frm.save() : Promise.resolve()).then(() => frm.call(method, args)).then(() => frm.reload_doc());
		if (frm.doc.status === "To Prepare") {
			frm.add_custom_button(__("Load Admitted Patients"), () => run("generate"));
			if ((frm.doc.patients || []).length) frm.add_custom_button(__("Prepared"), () => run("mark_prepared")).addClass("btn-primary");
		}
		if (frm.doc.status === "Prepared") {
			const wards = [...new Set((frm.doc.patients || []).filter((l) => !l.is_npo && !l.delivered).map((l) => l.ward).filter(Boolean))];
			frm.add_custom_button(__("Confirm Delivery"), () =>
				frappe.prompt(
					{ fieldname: "ward", fieldtype: "Select", label: __("Ward"), options: [""].concat(wards), description: __("Leave empty for every ward") },
					({ ward }) => run("confirm_delivery", { ward: ward || null }),
					__("Confirm Delivery")
				)
			).addClass("btn-primary");
		}
		frm.add_custom_button(__("Kitchen Production"), () => frappe.set_route("query-report", "Kitchen Production", { date: frm.doc.meal_date }));
	},
});
