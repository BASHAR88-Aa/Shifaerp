frappe.query_reports["Near Expiry Medicines"] = {
	filters: [
		{ fieldname: "days", label: __("Expiring Within (Days)"), fieldtype: "Int", default: 90, reqd: 1 },
		{ fieldname: "warehouse", label: __("Warehouse"), fieldtype: "Link", options: "Warehouse" },
		{ fieldname: "item_group", label: __("Item Group"), fieldtype: "Link", options: "Item Group" },
		{ fieldname: "item_code", label: __("Item"), fieldtype: "Link", options: "Item" },
		{ fieldname: "include_expired", label: __("Include Expired"), fieldtype: "Check", default: 1 },
	],
	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		if (column.fieldname === "expiry_status" && data) {
			const color = data.days_left < 0 ? "red" : data.days_left <= 30 ? "orange" : "blue";
			value = `<span class="indicator-pill ${color}">${value}</span>`;
		}
		return value;
	},
};
