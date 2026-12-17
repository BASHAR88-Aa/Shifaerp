// The set's way round the CSSD: Washed and Packed, Issue (to a ward or theatre), Return, and its label.
frappe.ui.form.on("Instrument Set", {
	refresh(frm) {
		const colors = { Sterile: "green", "Issued Out": "blue", "Sterility Expired": "orange", Recalled: "red" };
		if (colors[frm.doc.status]) frm.dashboard.set_headline_alert(__(frm.doc.status), colors[frm.doc.status]);
		if (frm.is_new()) return;
		const run = (method, args) => frm.call(method, args).then(() => frm.reload_doc());
		if (["Received Dirty", "Sterility Expired", "Recalled"].includes(frm.doc.status)) {
			frm.add_custom_button(__("Washed and Packed"), () => run("pack")).addClass("btn-primary");
		}
		if (frm.doc.status === "Sterile") {
			frm.add_custom_button(__("Issue Set"), () =>
				frappe.prompt(
					[
						{ fieldname: "issued_to", fieldtype: "Link", options: "Healthcare Service Unit", label: __("Issued To"), reqd: 1 },
						{ fieldname: "issue_reference", fieldtype: "Data", label: __("Issue Reference"), description: __("Operation, patient or room") },
					],
					(values) => run("issue", values),
					__("Issue Instrument Set")
				)
			).addClass("btn-primary");
		}
		if (frm.doc.status === "Issued Out") {
			frm.add_custom_button(__("Return Set"), () =>
				frappe.prompt(
					[
						{ fieldname: "complete", fieldtype: "Check", label: __("Returned Complete"), default: 1 },
						{ fieldname: "note", fieldtype: "Data", label: __("Note"), depends_on: "eval:!doc.complete" },
					],
					(values) => run("return_set", values),
					__("Return Set")
				)
			);
		}
		frm.add_custom_button(__("Print Label"), () => {
			const params = new URLSearchParams({ doctype: frm.doctype, name: frm.doc.name, format: "Shifa Instrument Set Label", no_letterhead: 1, trigger_print: 1 });
			window.open(`/printview?${params}`, "_blank");
		});
	},
});
