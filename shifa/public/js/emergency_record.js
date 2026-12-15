// A wristband for every emergency patient, printed as soon as they are registered.
frappe.ui.form.on("Emergency Record", {
	refresh(frm) {
		add_identify_button(frm);
		shifa.show_clearance(frm, ["Registered", "Triaged", "In Treatment", "Awaiting Disposition"]);
		render_medicines(frm);
		if (frm.is_new() || !frm.doc.patient || ["Closed", "Cancelled"].includes(frm.doc.status)) return;
		frm.add_custom_button(__("Print Wristband"), () => shifa.print_wristband(frm.doc.patient));
	},
});

// Healthcare's "Identify Patient" (merge the unidentified file into the real one) sits under
// Actions, where staff did not find it. Show it as a highlighted button while the patient is unknown.
function add_identify_button(frm) {
	if (frm.is_new() || !(frm.doc.patient || "").startsWith("ER-")) return;
	const label = __("Identify Patient");
	const item = frm.page.wrapper.find(`.dropdown-item[data-label="${encodeURIComponent(label)}"]`).first();
	if (!item.length) return;
	frm.add_custom_button(label, () => item.trigger("click")).addClass("btn-primary");
}

// The medicines ordered in this visit, each with a "Given" button for the nurse. They are
// dispensed from the emergency store.
function render_medicines(frm) {
	const field = frm.fields_dict.shifa_medicines_html;
	if (!field) return;
	if (frm.is_new()) {
		field.$wrapper.empty();
		return;
	}
	frappe.call("shifa.emergency_room.medicines.get_medicines", { emergency_record: frm.doc.name }).then((r) => {
		const rows = r.message || [];
		if (!rows.length) {
			field.$wrapper.html(`<p class="text-muted small">${__("No medicines ordered in this visit yet.")}</p>`);
			return;
		}
		const esc = frappe.utils.escape_html;
		const body = rows
			.map((row) => {
				const given = row.shifa_given_at
					? `<span class="indicator-pill green">${__("Given")}</span>
						<span class="text-muted small">${esc(row.given_by_name || "")} · ${frappe.datetime.str_to_user(row.shifa_given_at)}</span>`
					: `<button class="btn btn-xs btn-primary shifa-give" data-name="${esc(row.name)}">${__("Mark Given")}</button>`;
				return `<tr>
					<td>${esc(row.item_name || "")}</td>
					<td>${esc(row.dosage || "")}</td>
					<td>${esc(String(row.quantity || ""))}</td>
					<td>${esc(row.practitioner_name || "")}</td>
					<td>${given}</td>
				</tr>`;
			})
			.join("");
		field.$wrapper.html(`<table class="table table-sm table-bordered">
			<thead><tr>
				<th>${__("Medicine")}</th><th>${__("Dosage")}</th><th>${__("Quantity")}</th>
				<th>${__("Ordered By")}</th><th>${__("Given")}</th>
			</tr></thead>
			<tbody>${body}</tbody>
		</table>`);
		field.$wrapper.find(".shifa-give").on("click", (event) => {
			frappe
				.call("shifa.emergency_room.medicines.mark_given", { medication_request: event.currentTarget.dataset.name })
				.then(() => render_medicines(frm));
		});
	});
}
