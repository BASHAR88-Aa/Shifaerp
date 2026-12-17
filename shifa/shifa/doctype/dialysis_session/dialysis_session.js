// Dialysis session: Start (needs the machine and the pre weight), Complete (needs the post weight),
// Missed, Cancel. Only machines of the patient's isolation group are offered.
frappe.ui.form.on("Dialysis Session", {
	setup(frm) {
		frm.set_query("machine", () => ({ filters: { disabled: 0, isolation: frm.doc.isolation || "Negative" } }));
	},
	refresh(frm) {
		if (frm.doc.isolation && frm.doc.isolation !== "Negative") frm.dashboard.set_headline_alert(__(frm.doc.isolation), "red");
		if (frm.doc.ktv && !frm.doc.adequate) frm.dashboard.set_headline_alert(__("Inadequate dialysis: Kt/V {0}", [frm.doc.ktv.toFixed(2)]), "orange");
		if (frm.is_new()) return;
		const run = (method) => frm.call(method).then(() => frm.reload_doc());
		if (frm.doc.status === "Scheduled") {
			frm.add_custom_button(__("Start Dialysis"), () => run("start")).addClass("btn-primary");
			frm.add_custom_button(__("Missed"), () => run("mark_missed"), __("Status"));
		}
		if (frm.doc.status === "On Dialysis") frm.add_custom_button(__("Complete Session"), () => run("complete")).addClass("btn-primary");
		if (["Scheduled", "On Dialysis", "Missed"].includes(frm.doc.status)) frm.add_custom_button(__("Cancel Session"), () => run("cancel_session"), __("Status"));
		frm.add_custom_button(__("Dialysis Board"), () => frappe.set_route("query-report", "Dialysis Board", { date: frm.doc.session_date }));
	},
	patient(frm) {
		if (!frm.doc.patient) return;
		frappe.db.get_value("Dialysis Patient", frm.doc.patient, "isolation").then(({ message }) => frm.set_value("isolation", (message && message.isolation) || "Negative"));
	},
	pre_weight: (frm) => frm.doc.dry_weight && frm.set_value("uf_goal", Math.max(flt(frm.doc.pre_weight) - flt(frm.doc.dry_weight), 0)),
});

frappe.ui.form.on("Dialysis Observation", {
	observations_add(frm, cdt, cdn) {
		frappe.model.set_value(cdt, cdn, "observation_time", frappe.datetime.now_time());
		frappe.model.set_value(cdt, cdn, "blood_flow", frm.doc.blood_flow);
	},
	systolic(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		const low = row.systolic && row.systolic < 90;
		frappe.model.set_value(cdt, cdn, "hypotension", low ? 1 : 0);
		if (low) frappe.show_alert({ message: __("Intradialytic hypotension"), indicator: "red" });
	},
});
