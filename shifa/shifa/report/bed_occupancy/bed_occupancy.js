frappe.query_reports["Bed Occupancy"] = {
	filters: [
		{
			fieldname: "company",
			label: __("Company"),
			fieldtype: "Link",
			options: "Company",
			default: frappe.defaults.get_user_default("Company"),
		},
		{
			fieldname: "ward",
			label: __("Ward"),
			fieldtype: "Link",
			options: "Healthcare Service Unit",
			get_query: () => ({ filters: { is_group: 1 } }),
		},
		{ fieldname: "status", label: __("Status"), fieldtype: "Select", options: "\nOccupied\nVacant\nCleaning" },
	],
	// A bed waiting for cleaning gets a "Ready" button that puts it back for admission.
	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		if (column.fieldname === "occupancy_status" && data && data.cleaning) {
			const bed = encodeURIComponent(data.bed);
			value = `<span class="indicator-pill orange">${value}</span>
				<button class="btn btn-xs btn-default shifa-bed-ready" data-bed="${bed}">${__("Ready")}</button>`;
		}
		return value;
	},
	onload(report) {
		$(report.page.wrapper).on("click", ".shifa-bed-ready", (event) => {
			const bed = decodeURIComponent(event.currentTarget.dataset.bed);
			frappe
				.call("shifa.inpatient.cleaning.mark_bed_clean", { service_unit: bed })
				.then(() => {
					frappe.show_alert({ message: __("Bed {0} is ready", [bed]), indicator: "green" });
					report.refresh();
				});
		});
	},
};
