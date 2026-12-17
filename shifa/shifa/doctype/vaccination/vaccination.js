// A dose: "Give" asks for the batch, its expiry and the site; a dose given in another centre is
// recorded without a batch.
frappe.ui.form.on("Vaccination", {
	refresh(frm) {
		if (frm.doc.status === "Overdue") frm.dashboard.set_headline_alert(__("Overdue"), "red");
		if (frm.doc.has_aefi) frm.dashboard.set_headline_alert(__("Adverse Event (AEFI)"), "orange");
		if (frm.is_new()) return;
		if (["Scheduled", "Overdue"].includes(frm.doc.status)) {
			frm.add_custom_button(__("Give"), () => shifa.give_vaccine(frm)).addClass("btn-primary");
			frm.add_custom_button(__("Not Given"), () => frm.call("not_given").then(() => frm.reload_doc()), __("Status"));
		} else if (!frm.doc.invoiced) {
			frm.add_custom_button(__("Reset"), () => frm.call("reset").then(() => frm.reload_doc()), __("Status"));
		}
		frm.add_custom_button(__("Print Vaccination Card"), () => shifa.print_vaccination_card(frm.doc.patient));
	},
	vaccine(frm) {
		if (!frm.doc.vaccine) return;
		frappe.db.get_value("Vaccine", frm.doc.vaccine, ["route", "default_site"]).then(({ message }) => {
			frm.set_value("route", message.route);
			frm.set_value("site", message.default_site);
		});
	},
});

shifa.give_vaccine = function (frm) {
	const d = new frappe.ui.Dialog({
		title: __("Give {0}", [frm.doc.vaccine]),
		fields: [
			{ fieldname: "given_elsewhere", fieldtype: "Check", label: __("Given Elsewhere") },
			{ fieldname: "batch_no", fieldtype: "Data", label: __("Batch / Lot No."), default: frm.doc.batch_no, depends_on: "eval:!doc.given_elsewhere" },
			{ fieldname: "expiry_date", fieldtype: "Date", label: __("Vaccine Expiry"), default: frm.doc.expiry_date, depends_on: "eval:!doc.given_elsewhere" },
			{ fieldname: "site", fieldtype: "Select", label: __("Injection Site"), options: frm.fields_dict.site.df.options, default: frm.doc.site },
			{ fieldname: "given_date", fieldtype: "Date", label: __("Given On"), default: frappe.datetime.get_today() },
		],
		primary_action_label: __("Give"),
		primary_action(values) {
			frm.call("give", values).then(() => {
				d.hide();
				frm.reload_doc();
			});
		},
	});
	d.show();
};
