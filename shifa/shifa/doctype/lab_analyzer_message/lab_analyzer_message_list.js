frappe.listview_settings["Lab Analyzer Message"] = {
	get_indicator(doc) {
		const colors = { Processed: "green", "Partly Matched": "orange", "Sample Not Found": "red", Error: "red", New: "blue" };
		return [__(doc.message_status), colors[doc.message_status] || "gray", "message_status,=," + doc.message_status];
	},
};
