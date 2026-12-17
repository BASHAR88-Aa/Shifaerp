// An imaging result opens its study in the PACS viewer.
frappe.ui.form.on("Observation", {
	refresh(frm) {
		if (frm.is_new() || !frm.doc.service_request || frm.doc.observation_category !== "Imaging") return;
		frappe.db.get_value("Service Request", frm.doc.service_request, "shifa_study_uid").then((r) => {
			if (!r.message || !r.message.shifa_study_uid) return;
			frm.add_custom_button(__("Open in PACS Viewer"), () =>
				frappe
					.call({ method: "shifa.connect.pacs.viewer_url", args: { service_request: frm.doc.service_request } })
					.then((res) => res.message && window.open(res.message, "_blank", "noopener"))
			);
		});
	},
});
