frappe.query_reports["Items Without Price"] = {
	filters: [
		{ fieldname: "price_list", label: __("Price List"), fieldtype: "Link", options: "Price List", get_query: () => ({ filters: { selling: 1 } }) },
		{ fieldname: "item_group", label: __("Item Group"), fieldtype: "Link", options: "Item Group" },
		{ fieldname: "all_items", label: __("Include Store Items"), fieldtype: "Check" },
	],
	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		if (column.fieldname === "billed_at_zero" && data && data.billed_at_zero) {
			value = `<span class="indicator-pill red">${value}</span>`;
		}
		return value;
	},
	onload(report) {
		report.page.add_inner_button(__("Price List"), () => frappe.set_route("List", "Item Price"));
	},
};
