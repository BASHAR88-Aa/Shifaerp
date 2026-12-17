// "My Shift" opens the user's open shift, or starts a new one.
frappe.listview_settings["Cashier Shift"] = {
	get_indicator(doc) {
		return doc.status === "Open" ? [__("Open"), "green", "status,=,Open"] : [__("Closed"), "gray", "status,=,Closed"];
	},
	onload(listview) {
		listview.page.add_inner_button(__("My Shift"), () =>
			frappe.call("shifa.shifa.doctype.cashier_shift.cashier_shift.my_shift").then(({ message }) => {
				if (message) frappe.set_route("Form", "Cashier Shift", message);
				else frappe.new_doc("Cashier Shift");
			})
		);
	},
};
