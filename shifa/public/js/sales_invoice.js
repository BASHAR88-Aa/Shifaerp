// Take payment for an invoice in dinars or dollars.
frappe.ui.form.on("Sales Invoice", {
	refresh(frm) {
		add_contract_split_button(frm);
		add_all_requests_button(frm);
		add_claim_details_button(frm);
		if (frm.doc.docstatus !== 1 || !frm.doc.patient || frm.doc.outstanding_amount <= 0 || frm.doc.is_return) return;
		frm.add_custom_button(__("Receive Payment (IQD / USD)"), () => receive_payment_dialog(frm));
		if (frappe.model.can_create("Online Payment Transaction")) {
			frm.add_custom_button(__("Payment Link"), () => payment_link_dialog(frm));
		}
	},
});

// The amount box is in the cash box's currency. Choosing the dollar box turns what is left on
// the bill into dollars at today's rate, shows the dinar value under the amount, and asks
// before taking more than the bill (the extra stays on the patient's account as an advance).
function receive_payment_dialog(frm) {
	const outstanding = frm.doc.outstanding_amount;
	let box = { currency: frm.doc.currency, company_currency: frm.doc.currency, rate: 1 };

	const dinars = (amount) => flt(amount) * box.rate;
	const fmt = (value, currency) => format_currency(value, currency, currency === box.company_currency ? 0 : 2);
	const show_value = () => {
		const amount = dialog.get_value("amount");
		dialog.set_df_property(
			"amount",
			"description",
			box.rate === 1
				? __("Left on the bill: {0}", [fmt(outstanding, box.company_currency)])
				: __("= {0} at {1} per {2}. Left on the bill: {3}", [
						fmt(dinars(amount), box.company_currency),
						format_number(box.rate, null, box.rate % 1 ? 2 : 0),
						box.currency,
						fmt(outstanding, box.company_currency),
				  ])
		);
	};
	const load_box = () => {
		const mode_of_payment = dialog.get_value("mode_of_payment");
		if (!mode_of_payment) return;
		frappe
			.call("shifa.accounts.payments.payment_currency", { mode_of_payment, company: frm.doc.company })
			.then(({ message }) => {
				box = message;
				dialog.fields_dict.amount.set_label(__("Amount ({0})", [box.currency]));
				dialog.set_value("amount", box.rate === 1 ? outstanding : Math.ceil((outstanding / box.rate) * 100) / 100);
				show_value();
			});
	};

	const dialog = new frappe.ui.Dialog({
		title: __("Receive Payment"),
		fields: [
			{
				fieldname: "mode_of_payment",
				fieldtype: "Link",
				options: "Mode of Payment",
				label: __("Mode of Payment"),
				default: "Cash",
				reqd: 1,
				description: __("Choose the dollar cash box to take dollars; they are converted at today's rate."),
				onchange: load_box,
			},
			{
				fieldname: "amount",
				fieldtype: "Float",
				label: __("Amount (in the cash box currency)"),
				default: outstanding,
				reqd: 1,
				onchange: show_value,
			},
		],
		primary_action_label: __("Receive"),
		primary_action(values) {
			const take = (allow_advance) =>
				frappe
					.call("shifa.accounts.payments.receive_payment", {
						patient: frm.doc.patient,
						company: frm.doc.company,
						sales_invoice: frm.doc.name,
						allow_advance: allow_advance ? 1 : 0,
						...values,
					})
					.then((r) => {
						dialog.hide();
						frappe.show_alert({ message: __("Payment {0} recorded", [r.message]), indicator: "green" });
						frm.reload_doc();
					});
			const extra = dinars(values.amount) - outstanding;
			if (extra > box.rate * 0.01 + 0.001) {
				frappe.confirm(
					__("{0} is more than the bill by {1}. Keep the extra on the patient's account as an advance?", [
						fmt(values.amount, box.currency),
						fmt(extra, box.company_currency),
					]),
					() => take(true)
				);
			} else {
				take(false);
			}
		},
	});
	dialog.show();
	load_box();
}

// Split a draft patient invoice between the patient and their contracted company or insurer.
function add_contract_split_button(frm) {
	if (frm.doc.docstatus !== 0 || frm.is_new() || !frm.doc.patient || frm.doc.shifa_contract_role) return;
	frappe.db.get_value("Patient", frm.doc.patient, "shifa_payer_contract").then(({ message }) => {
		if (!message || !message.shifa_payer_contract) return;
		frm.add_custom_button(__("Split with {0}", [message.shifa_payer_contract]), () => {
			frappe
				.call("shifa.accounts.contracts.split_for_contract", { sales_invoice: frm.doc.name })
				.then((r) => {
					frappe.show_alert({
						message: __("Contract share moved to {0}", [r.message.contract_invoice]),
						indicator: "green",
					});
					frm.reload_doc();
				});
		});
	});
}

// Marley's "Get Items From > Healthcare Services / Prescriptions" dialogs read the patient
// from the text box, and Shifa shows patient names in link boxes, so they looked up the
// name as if it were the patient ID ("Patient ... not found"). Make the dialog's patient
// box show the ID. Marley's script runs in the same scope just before this one, so its
// set_primary_action (called by both dialogs before they open) is reachable here.
if (typeof set_primary_action === "function") {
	const marley_set_primary_action = set_primary_action;
	set_primary_action = function (frm, dialog, ...rest) {
		const field = dialog.fields_dict.patient;
		if (field) {
			field.is_title_link = () => false;
			field.set_formatted_input(field.get_value());
		}
		keep_items_on_add(frm, dialog);
		return marley_set_primary_action(frm, dialog, ...rest);
	};
}

// Marley's "Add" emptied the invoice first, so picking the prescriptions after the healthcare
// services (or the other way round) wiped the rows already there. Only the blank starting row
// goes now; the picked items are added after what the invoice already has.
function keep_items_on_add(frm, dialog) {
	if (dialog.__shifa_keeps_items) return;
	dialog.__shifa_keeps_items = true;
	const set_action = dialog.set_primary_action;
	dialog.set_primary_action = function (label, click) {
		if (typeof click !== "function") return set_action.call(this, label, click);
		return set_action.call(this, label, async function (...args) {
			const set_value = frm.set_value;
			frm.set_value = function (field, value, ...more) {
				if (field === "items" && Array.isArray(value) && !value.length) {
					frm.doc.items = (frm.doc.items || []).filter((row) => row.item_code);
					frm.doc.items.forEach((row, i) => (row.idx = i + 1));
					frm.refresh_field("items");
					return Promise.resolve();
				}
				return set_value.call(this, field, value, ...more);
			};
			try {
				return await click.apply(this, args);
			} finally {
				frm.set_value = set_value;
			}
		});
	};
}

// "Get Items From > Prescriptions" asked the pharmacist to find the encounter by its number.
// Open it on the patient's latest prescription that is not yet dispensed, and name the patient.
(() => {
	const Dialog = frappe.ui.Dialog;
	if (Dialog.prototype.__shifa_prescriptions) return;
	Dialog.prototype.__shifa_prescriptions = true;
	const show = Dialog.prototype.show;
	Dialog.prototype.show = function (...args) {
		const result = show.apply(this, args);
		if (this.title === __("Get Items from Prescriptions") && this.fields_dict?.encounter && !this.__shifa_filled) {
			this.__shifa_filled = true;
			// after the window has finished opening, which resets its fields
			this.$wrapper.one("shown.bs.modal", () => fill_prescription_dialog(this));
		}
		return result;
	};
})();

function fill_prescription_dialog(dialog) {
	const patient = dialog.get_value("patient");
	if (!patient) return;
	frappe.db.get_value("Patient", patient, "patient_name").then(({ message }) => {
		if (message?.patient_name) dialog.set_df_property("patient", "description", message.patient_name);
	});
	if (dialog.get_value("encounter")) return;
	frappe
		.call("shifa.overrides.sales_invoice.latest_prescription", { patient })
		.then(({ message }) => message && dialog.set_value("encounter", message));
}

// One click for everything the patient still owes: the consultation, lab tests, imaging,
// procedures and other services, and the prescribed medicines. All are ticked; untick any that
// should wait, then Add. They go after what the invoice already has.
function add_all_requests_button(frm) {
	if (frm.doc.docstatus !== 0 || frm.doc.is_return) return;
	frm.add_custom_button(__("All Patient Requests"), () => pick_all_requests(frm), __("Get Items From"));
}

function pick_all_requests(frm) {
	if (!frm.doc.patient) {
		frappe.throw(__("Please select a Patient to be invoiced"));
	}
	frappe
		.call({
			method: "shifa.accounts.patient_requests.get_unbilled_requests",
			args: { patient: frm.doc.patient, company: frm.doc.company, customer: frm.doc.customer },
			freeze: true,
		})
		.then(({ message }) => {
			const on_invoice = new Set((frm.doc.items || []).map((row) => `${row.reference_dt}|${row.reference_dn}`));
			const rows = (message || []).filter((row) => !on_invoice.has(`${row.dt}|${row.dn}`));
			if (!rows.length) {
				frappe.msgprint(__("This patient has no requests left to bill"));
				return;
			}
			const dialog = new frappe.ui.Dialog({
				title: __("All Patient Requests"),
				fields: [
					{
						fieldtype: "MultiCheck",
						fieldname: "requests",
						label: __("Requests"),
						columns: 1,
						options: rows.map((row, i) => ({
							label: `${row.label}${row.qty > 1 ? ` × ${row.qty}` : ""} (${__(row.dt)})`,
							value: String(i),
							checked: 1,
						})),
					},
				],
				primary_action_label: __("Add"),
				primary_action(values) {
					const picked = (values.requests || []).map((i) => rows[cint(i)]);
					if (!picked.length) return frappe.msgprint(__("Tick at least one request"));
					dialog.hide();
					frm.doc.items = (frm.doc.items || []).filter((row) => row.item_code);
					frappe
						.call({ doc: frm.doc, method: "set_healthcare_services", args: { checked_values: picked }, freeze: true })
						.then(() => {
							frm.trigger("validate");
							frm.refresh_fields();
						});
				},
			});
			dialog.show();
		});
}

// A link and QR code the patient opens on their phone to pay what is left on the bill by ZainCash
// or Qi Card. The amount is fixed on the server from the invoice.
function payment_link_dialog(frm) {
	frappe.call({ method: "shifa.connect.payments.create_payment_link", args: { sales_invoice: frm.doc.name }, freeze: true }).then(({ message }) => {
		const providers = (message.providers || []).map((p) => __(p)).join(" / ") || __("None enabled yet (Shifa Settings > External Connections)");
		const url = frappe.utils.escape_html(message.url);
		const dialog = new frappe.ui.Dialog({
			title: __("Payment Link"),
			fields: [
				{
					fieldtype: "HTML",
					fieldname: "link",
					options: `<div style="text-align:center">
						<img src="${message.qr}" style="width:220px;height:220px" alt="QR">
						<div style="font-size:1.4em;font-weight:600;margin:.5em 0">${format_currency(message.amount, "IQD", 0)}</div>
						<div class="text-muted small">${__("Pay by")}: ${frappe.utils.escape_html(providers)}</div>
						<input class="form-control" style="direction:ltr;margin-top:.75em" readonly value="${url}">
					</div>`,
				},
			],
			primary_action_label: __("Copy Link"),
			primary_action() {
				frappe.utils.copy_to_clipboard(message.url);
			},
			secondary_action_label: __("Open"),
			secondary_action() {
				frappe.set_route("Form", "Online Payment Transaction", message.name);
				dialog.hide();
			},
		});
		dialog.show();
	});
}

// The insurer's invoice: ICD-10 diagnoses, service date, doctor's licence and eligibility reference
// from the visit, for the claim file. Only empty fields are filled.
function add_claim_details_button(frm) {
	if (frm.is_new() || frm.doc.shifa_contract_role !== "Contract Share" || frm.doc.docstatus === 2) return;
	if (!frm.has_perm("write")) return;
	frm.add_custom_button(__("Fill Claim Details"), () =>
		frappe
			.call({ method: "shifa.connect.dhamani.refresh_claim_details", args: { sales_invoice: frm.doc.name }, freeze: true })
			.then(() => frm.reload_doc())
	);
}
