frappe.listview_settings["Patient Package"] = {
	get_indicator(doc) {
		const colors = { Quoted: "blue", Active: "orange", Billed: "green", Cancelled: "red" };
		return [__(doc.status), colors[doc.status] || "gray", "status,=," + doc.status];
	},
};
