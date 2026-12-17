// Imaging orders: the PACS viewer once images are in, the radiology reception's "Patient Arrived",
// and sending the HL7 order again when the interface engine did not get it.
frappe.ui.form.on("Service Request", {
	refresh(frm) {
		if (!frm.doc.shifa_accession_number || frm.doc.docstatus !== 1) return;
		const status = frm.doc.shifa_imaging_status;
		if (["Images Acquired", "Preliminary Report"].includes(status)) {
			frm.add_custom_button(__("Open in PACS Viewer"), () => shifa.open_pacs_viewer(frm.doc.name));
		}
		if (!frm.has_perm("write")) return;
		if (status === "Scheduled") {
			frm.add_custom_button(__("Patient Arrived"), () =>
				frappe
					.call({ method: "shifa.connect.pacs.patient_arrived", args: { service_request: frm.doc.name } })
					.then(() => frm.reload_doc())
			);
		}
		if (frm.doc.shifa_hl7_status === "Send Failed") {
			frm.add_custom_button(__("Send HL7 Order Again"), () =>
				frappe
					.call({ method: "shifa.connect.pacs.resend_order", args: { service_request: frm.doc.name }, freeze: true })
					.then(() => frm.reload_doc())
			);
		}
	},
});

frappe.provide("shifa");
shifa.open_pacs_viewer = (service_request) =>
	frappe
		.call({ method: "shifa.connect.pacs.viewer_url", args: { service_request } })
		.then((r) => r.message && window.open(r.message, "_blank", "noopener"));
