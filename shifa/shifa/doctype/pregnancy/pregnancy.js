// The pregnancy file: EDD by Naegele's rule as soon as the LMP is typed, the gestational age as of
// today, the visit alerts at the top, and the delivery / miscarriage / close buttons.
frappe.ui.form.on("Pregnancy", {
	setup(frm) {
		frm.set_query("patient", () => ({ filters: { sex: "Female" } }));
	},
	refresh(frm) {
		show_alerts(frm);
		if (frm.is_new()) return;
		frm.add_custom_button(__("Print Antenatal Card"), () => frm.print_doc());
		if (frm.doc.status === "Ongoing") {
			if (frappe.model.can_create("Delivery Record")) {
				frm.add_custom_button(__("Record Delivery"), () =>
					frappe.new_doc("Delivery Record", { pregnancy: frm.doc.name, practitioner: frm.doc.practitioner })
				).addClass("btn-primary");
			}
			frm.add_custom_button(__("Miscarriage"), () =>
				frappe.confirm(__("Close this pregnancy as a miscarriage?"), () => set_status(frm, "Miscarriage"))
			, __("Status"));
			frm.add_custom_button(__("Close"), () => set_status(frm, "Closed"), __("Status"));
		} else if (frm.doc.status !== "Gave Birth") {
			frm.add_custom_button(__("Reopen"), () => set_status(frm, "Ongoing"), __("Status"));
		}
		frm.add_custom_button(__("Deliveries"), () => frappe.set_route("List", "Delivery Record", { pregnancy: frm.doc.name }), __("View"));
	},
	lmp(frm) {
		if (!frm.doc.lmp) return;
		frm.set_value("edd", frappe.datetime.add_days(frm.doc.lmp, 280));
		const days = Math.max(frappe.datetime.get_diff(frappe.datetime.get_today(), frm.doc.lmp), 0);
		frm.set_value("gestational_age", `${Math.floor(days / 7)}+${days % 7}`);
	},
});

frappe.ui.form.on("Antenatal Visit", {
	visit_date(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		if (!frm.doc.lmp || !row.visit_date) return;
		const days = Math.max(frappe.datetime.get_diff(row.visit_date, frm.doc.lmp), 0);
		frappe.model.set_value(cdt, cdn, "gestational_age", `${Math.floor(days / 7)}+${days % 7}`);
	},
});

function set_status(frm, status) {
	frm.call("set_status", { status }).then(() => frm.reload_doc());
}

function show_alerts(frm) {
	const notes = [];
	if (frm.doc.risk_level === "High Risk") notes.push(__("High Risk"));
	if (frm.doc.rh_negative) notes.push(__("Rh Negative"));
	if (frm.doc.status === "Ongoing" && frm.doc.lmp) {
		const days = frappe.datetime.get_diff(frappe.datetime.get_today(), frm.doc.lmp);
		if (days >= 287) notes.push(__("Post-term pregnancy (41+ weeks)"));
	}
	const last = (frm.doc.visits || []).filter((v) => v.alert).slice(-1)[0];
	if (last) notes.push(`${__("Last visit")}: ${last.alert}`);
	if (notes.length) frm.dashboard.set_headline_alert(notes.map(frappe.utils.escape_html).join(" · "), "red");
}
