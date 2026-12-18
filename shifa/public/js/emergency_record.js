// A wristband for every emergency patient, printed as soon as they are registered.
frappe.ui.form.on("Emergency Record", {
	refresh(frm) {
		add_identify_button(frm);
		show_triage(frm);
		shifa.show_clearance(frm, ["Registered", "Triaged", "In Treatment", "Awaiting Disposition"]);
		render_medicines(frm);
		add_emergency_support_buttons(frm);
		replace_disposition_button(frm);
		if (frm.is_new() || !frm.doc.patient || ["Closed", "Cancelled"].includes(frm.doc.status)) return;
		frm.add_custom_button(__("Print Wristband"), () => shifa.print_wristband(frm.doc.patient));
	},
});

// Healthcare's Disposition dialog offers a fixed list: it misses "Referred to Clinic" and "Left
// Against Medical Advice", and cannot ask where a transferred patient goes, which Shifa requires.
function replace_disposition_button(frm) {
	if (frm.is_new() || ["Closed", "Cancelled"].includes(frm.doc.status)) return;
	const label = __("Disposition");
	const group = __("Actions");
	frm.remove_custom_button(label, group);
	frm.add_custom_button(label, () => {
		const options = (frappe.meta.get_docfield("Emergency Record", "disposition").options || "")
			.split("\n")
			.filter(Boolean)
			.map((value) => ({ value, label: __(value) }));
		frappe.prompt(
			[
				{ fieldname: "disposition", fieldtype: "Select", options, label: __("Disposition"), reqd: 1 },
				{
					fieldname: "transfer_facility",
					fieldtype: "Data",
					label: __("Transferred To"),
					depends_on: "eval:doc.disposition=='Transferred'",
					mandatory_depends_on: "eval:doc.disposition=='Transferred'",
				},
				{ fieldname: "notes", fieldtype: "Small Text", label: __("Notes") },
			],
			(values) =>
				frappe
					.call("shifa.emergency_room.triage.set_disposition", {
						emergency_record: frm.doc.name,
						...values,
					})
					.then(() => frm.reload_doc()),
			__("Set Disposition"),
			__("Save")
		);
	}, group);
}

// The ambulance trip that brought the patient, an ambulance for a transfer, and a blood request.
function add_emergency_support_buttons(frm) {
	if (frm.is_new() || !frm.doc.patient) return;
	const group = __("Support Services");
	if (frappe.model.can_read("Ambulance Trip")) {
		frappe.db.get_value("Ambulance Trip", { emergency_record: frm.doc.name }, "name").then(({ message }) => {
			if (message && message.name) frm.add_custom_button(__("Ambulance Trip"), () => frappe.set_route("Form", "Ambulance Trip", message.name), group);
		});
	}
	if (["Closed", "Cancelled"].includes(frm.doc.status)) return;
	if (frappe.model.can_create("Ambulance Trip")) {
		frm.add_custom_button(__("Ambulance Transfer"), () =>
			frappe.call("shifa.support.ambulance.new_trip", { emergency_record: frm.doc.name }).then(({ message }) => frappe.new_doc("Ambulance Trip", message)),
			group
		);
	}
	if (frappe.model.can_create("Blood Request")) {
		frm.add_custom_button(__("Blood Request"), () =>
			frappe.call("shifa.support.blood_bank.new_request", { emergency_record: frm.doc.name }).then(({ message }) => frappe.new_doc("Blood Request", message)),
			group
		);
	}
}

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

// ESI triage: the level suggested by the vital signs follows the nurse's typing; the level the
// staff decide starts as the suggestion and stays theirs. A medico-legal case is flagged on top.
const SHIFA_TRIAGE_VITALS = [
	"shifa_systolic_bp",
	"shifa_pulse",
	"shifa_respiratory_rate",
	"shifa_spo2",
	"shifa_gcs",
	"shifa_pain_score",
	"shifa_temperature",
];
const SHIFA_MEDICO_LEGAL_CASES = ["Road Traffic Accident", "Assault", "Burn", "Poisoning", "Gunshot / Blast Injury"];

function show_triage(frm) {
	if (frm.doc.shifa_medico_legal) {
		const report = frm.doc.shifa_police_report_number
			? __("Police Report No.") + ": " + frappe.utils.escape_html(frm.doc.shifa_police_report_number)
			: __("No police report number yet");
		frm.dashboard.set_headline_alert(`<b>${__("Medico-Legal Case")}</b> · ${report}`, "red");
	}
	if (frm.doc.shifa_suggested_esi && frm.doc.shifa_esi_level !== frm.doc.shifa_suggested_esi && !frm.is_new()) {
		frm.add_custom_button(__("Use Suggested ESI Level"), () => frm.set_value("shifa_esi_level", frm.doc.shifa_suggested_esi));
	}
}

function refresh_suggested_esi(frm) {
	const d = frm.doc;
	frappe
		.call("shifa.emergency_room.triage.suggest", {
			systolic_bp: d.shifa_systolic_bp,
			pulse: d.shifa_pulse,
			respiratory_rate: d.shifa_respiratory_rate,
			spo2: d.shifa_spo2,
			gcs: d.shifa_gcs,
			pain_score: d.shifa_pain_score,
			temperature: d.shifa_temperature,
		})
		.then((r) => {
			const suggested = r.message || "";
			const followed = !d.shifa_esi_level || d.shifa_esi_level === d.shifa_suggested_esi;
			frm.set_value("shifa_suggested_esi", suggested);
			if (followed && suggested) frm.set_value("shifa_esi_level", suggested);
		});
}

frappe.ui.form.on("Emergency Record", {
	...Object.fromEntries(SHIFA_TRIAGE_VITALS.map((field) => [field, (frm) => refresh_suggested_esi(frm)])),
	shifa_case_type(frm) {
		if (SHIFA_MEDICO_LEGAL_CASES.includes(frm.doc.shifa_case_type)) frm.set_value("shifa_medico_legal", 1);
	},
});
