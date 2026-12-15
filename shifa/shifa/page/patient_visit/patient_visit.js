// The patient's visit on one screen: what happened today in order, what it cost, what was paid,
// what is still owed, and one button to bill everything left.
frappe.pages["patient-visit"].on_page_load = function (wrapper) {
	frappe.ui.make_app_page({ parent: wrapper, title: __("Patient Visit"), single_column: true });
	wrapper.visit = new ShifaPatientVisit(wrapper);
	$(wrapper).on("show", () => wrapper.visit.from_route());
};

const SHIFA_VISIT_ICONS = {
	appointment: ["calendar-days", "#2563eb"],
	emergency: ["siren", "#dc2626"],
	admission: ["bed-double", "#7c3aed"],
	encounter: ["stethoscope", "#0d9488"],
	order: ["clipboard-list", "#64748b"],
	medicine: ["pill", "#ea580c"],
	result: ["flask-conical", "#0891b2"],
	invoice: ["receipt", "#ca8a04"],
	payment: ["banknote", "#16a34a"],
};

class ShifaPatientVisit {
	constructor(wrapper) {
		this.page = wrapper.page;
		this.patient = this.page.add_field({
			fieldname: "patient",
			label: __("Patient"),
			fieldtype: "Link",
			options: "Patient",
			change: () => this.refresh(),
		});
		this.date = this.page.add_field({
			fieldname: "date",
			label: __("Date"),
			fieldtype: "Date",
			default: frappe.datetime.get_today(),
			change: () => this.refresh(),
		});
		this.page.set_secondary_action(__("Refresh"), () => this.refresh(), "refresh");
		this.$body = $(`<div class="shifa-visit"></div>`).appendTo(this.page.main);
		this.style();
	}

	from_route() {
		const patient = frappe.get_route()[1] || frappe.route_options?.patient;
		frappe.route_options = null;
		if (patient && patient !== this.patient.get_value()) {
			this.patient.set_value(patient);
		} else {
			this.refresh();
		}
	}

	refresh() {
		const patient = this.patient.get_value();
		if (!patient) {
			this.$body.html(`<div class="sv-empty">${__("Choose a patient to see their visit")}</div>`);
			return;
		}
		frappe
			.call("shifa.reception.visit.get_visit", { patient, date: this.date.get_value() })
			.then((r) => this.render(r.message));
	}

	money(value) {
		return format_currency(value || 0, frappe.defaults.get_default("currency"), 0);
	}

	render(v) {
		const p = v.patient;
		const facts = [
			p.file_number ? `${__("File Number")}: <b>${frappe.utils.escape_html(p.file_number)}</b>` : "",
			p.age != null ? `${__("Age")}: ${p.age}` : "",
			p.sex,
			p.mobile ? `<span dir="ltr">${frappe.utils.escape_html(p.mobile)}</span>` : "",
		].filter(Boolean);

		const events = v.events.length
			? v.events
					.map((e) => {
						const [icon, color] = SHIFA_VISIT_ICONS[e.kind] || ["circle", "#64748b"];
						const time = frappe.datetime.str_to_user(e.time).split(" ").pop().slice(0, 5);
						const amount = e.amount != null ? `<div class="sv-amount">${this.money(e.amount)}</div>` : "";
						return `
						<a class="sv-event" href="/desk/${frappe.router.slug(e.doctype)}/${encodeURIComponent(e.name)}">
							<div class="sv-time">${time}</div>
							<div class="sv-dot" style="background:${color}">${frappe.utils.icon(icon, "sm")}</div>
							<div class="sv-text">
								<div class="sv-title">${frappe.utils.escape_html(e.title)}</div>
								${e.detail ? `<div class="sv-detail">${frappe.utils.escape_html(e.detail)}</div>` : ""}
							</div>
							${e.status ? `<span class="sv-status">${frappe.utils.escape_html(e.status)}</span>` : ""}
							${amount}
						</a>`;
					})
					.join("")
			: `<div class="sv-empty">${__("Nothing recorded for this patient on this day")}</div>`;

		const unbilled = v.unbilled.length
			? `<div class="sv-unbilled">
					<div class="sv-label">${__("Not billed yet")} (${v.unbilled.length})</div>
					<ul>${v.unbilled
						.map((u) => `<li>${frappe.utils.escape_html(u.label)}${u.qty > 1 ? ` × ${u.qty}` : ""} <small>${frappe.utils.escape_html(u.type)}</small></li>`)
						.join("")}</ul>
					${v.can_bill ? `<button class="btn btn-primary btn-sm sv-bill">${__("Bill everything left")}</button>` : ""}
				</div>`
			: `<div class="sv-unbilled sv-done">${__("Everything is billed")}</div>`;

		this.$body.html(`
			<div class="sv-head">
				<div>
					<div class="sv-name">${frappe.utils.escape_html(p.patient_name)}</div>
					<div class="sv-facts">${facts.join(" · ")}</div>
				</div>
				<a class="btn btn-default btn-sm" href="/desk/patient/${encodeURIComponent(p.name)}">${__("Patient File")}</a>
			</div>
			<div class="sv-cards">
				<div class="sv-card"><div class="sv-label">${__("Billed today")}</div><div class="sv-value">${this.money(v.billed)}</div></div>
				<div class="sv-card"><div class="sv-label">${__("Paid today")}</div><div class="sv-value sv-green">${this.money(v.paid)}</div></div>
				<div class="sv-card"><div class="sv-label">${__("Still owed")}</div><div class="sv-value ${v.owed > 0 ? "sv-red" : ""}">${this.money(v.owed)}</div></div>
			</div>
			<div class="sv-grid">
				<div class="sv-timeline">${events}</div>
				${unbilled}
			</div>`);

		this.$body.find(".sv-bill").on("click", () =>
			frappe
				.call({ method: "shifa.reception.visit.bill_visit", args: { patient: p.name }, freeze: true })
				.then((r) => r.message && frappe.set_route("Form", "Sales Invoice", r.message))
		);
	}

	style() {
		if (document.getElementById("shifa-visit-style")) return;
		$(`<style id="shifa-visit-style">
			.shifa-visit { padding: var(--padding-md) 0; }
			.shifa-visit .sv-empty { padding: 2rem; text-align: center; color: var(--text-muted); border: 1px dashed var(--border-color); border-radius: var(--border-radius-lg); }
			.shifa-visit .sv-head { display: flex; justify-content: space-between; align-items: center; gap: 1rem; margin-bottom: 1rem; }
			.shifa-visit .sv-name { font-size: 1.4rem; font-weight: 700; }
			.shifa-visit .sv-facts { color: var(--text-muted); }
			.shifa-visit .sv-cards { display: grid; grid-template-columns: repeat(3, 1fr); gap: .75rem; margin-bottom: 1rem; }
			.shifa-visit .sv-card { border: 1px solid var(--border-color); border-radius: var(--border-radius-lg); padding: .75rem 1rem; background: var(--card-bg); }
			.shifa-visit .sv-label { color: var(--text-muted); font-size: .85rem; }
			.shifa-visit .sv-value { font-size: 1.35rem; font-weight: 700; }
			.shifa-visit .sv-green { color: var(--green-600, #16a34a); }
			.shifa-visit .sv-red { color: var(--red-600, #dc2626); }
			.shifa-visit .sv-grid { display: grid; grid-template-columns: 2fr 1fr; gap: 1rem; align-items: start; }
			.shifa-visit .sv-timeline { border: 1px solid var(--border-color); border-radius: var(--border-radius-lg); background: var(--card-bg); }
			.shifa-visit .sv-event { display: flex; align-items: center; gap: .75rem; padding: .6rem 1rem; border-bottom: 1px solid var(--border-color); color: inherit; text-decoration: none; }
			.shifa-visit .sv-event:last-child { border-bottom: 0; }
			.shifa-visit .sv-event:hover { background: var(--bg-light-gray); }
			.shifa-visit .sv-time { width: 3rem; color: var(--text-muted); font-variant-numeric: tabular-nums; direction: ltr; }
			.shifa-visit .sv-dot { width: 2rem; height: 2rem; border-radius: 50%; display: flex; align-items: center; justify-content: center; flex: none; }
			.shifa-visit .sv-dot svg { stroke: #fff; }
			.shifa-visit .sv-text { flex: 1; min-width: 0; }
			.shifa-visit .sv-title { font-weight: 600; }
			.shifa-visit .sv-detail { color: var(--text-muted); font-size: .85rem; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
			.shifa-visit .sv-status { font-size: .75rem; padding: .1rem .5rem; border-radius: 999px; background: var(--bg-light-gray); white-space: nowrap; }
			.shifa-visit .sv-amount { font-weight: 700; white-space: nowrap; }
			.shifa-visit .sv-unbilled { border: 1px solid var(--orange-300, #fdba74); background: var(--orange-50, #fff7ed); border-radius: var(--border-radius-lg); padding: .75rem 1rem; }
			.shifa-visit .sv-unbilled ul { padding-inline-start: 1.1rem; margin: .5rem 0 .75rem; }
			.shifa-visit .sv-unbilled small { color: var(--text-muted); }
			.shifa-visit .sv-done { border-color: var(--green-300, #86efac); background: var(--green-50, #f0fdf4); color: var(--green-700, #15803d); }
			@media (max-width: 768px) { .shifa-visit .sv-grid, .shifa-visit .sv-cards { grid-template-columns: 1fr; } }
		</style>`).appendTo(document.head);
	}
}
