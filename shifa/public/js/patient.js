frappe.ui.form.on("Patient", {
	validate(frm) {
		// Lab normal ranges and children's doses depend on the age.
		if (frm.is_new() && !frm.doc.dob) {
			frappe.throw(__("Enter the birth date or the age of the patient"));
		}
	},
	refresh(frm) {
		if (frm.is_new()) return;
		frm.add_custom_button(__("Print Wristband"), () => shifa.print_wristband(frm.doc.name)).addClass("btn-primary");
		frm.add_custom_button(__("Today's Visit"), () => frappe.set_route("patient-visit", frm.doc.name));
		shifa.add_document_buttons(frm, { patient: frm.doc.name });
		shifa.add_specialty_buttons(frm, { patient: frm.doc.name, sex: frm.doc.sex, dob: frm.doc.dob });
		if (frappe.model.can_create("Payment Entry")) {
			// a deposit without an admission: the patient's next invoices use it
			frm.add_custom_button(
				__("Collect Deposit"),
				() => shifa.collect_deposit("shifa.inpatient.deposit.collect_patient_deposit", { patient: frm.doc.name }),
				__("Billing")
			);
			// what is left of a deposit after the final bill
			frm.add_custom_button(
				__("Refund to Patient"),
				() =>
					shifa.collect_deposit(
						"shifa.accounts.payments.refund_payment",
						{ patient: frm.doc.name, company: frappe.defaults.get_user_default("Company") },
						null,
						__("Refund to Patient")
					),
				__("Billing")
			);
		}
		if (frappe.model.can_create("Dhamani Eligibility Check")) {
			frm.add_custom_button(
				__("Check Dhamani Eligibility"),
				() =>
					frappe
						.call({ method: "shifa.connect.dhamani.new_eligibility_check", args: { patient: frm.doc.name }, freeze: true })
						.then((r) => frappe.set_route("Form", "Dhamani Eligibility Check", r.message)),
				__("Billing")
			);
		}
		shifa_duplicate_files(frm);
		if (!frappe.model.can_write("Patient")) return;
		const label = frm.doc.user_id ? __("Reset Portal Password") : __("Give Portal Access");
		frm.add_custom_button(label, () => shifa_portal_access(frm), __("Actions"));
	},
});

function shifa_portal_access(frm) {
	frappe
		.call({ method: "shifa.portal.create_portal_access", args: { patient: frm.doc.name }, freeze: true })
		.then((r) => {
			frm.reload_doc();
			const { login, password } = r.message;
			const url = `${window.location.origin}/my-health`;
			const esc = frappe.utils.escape_html;
			const slip = `
				<div dir="rtl" style="font-size:15px; line-height:2">
					<div><b>${esc(frm.doc.patient_name)}</b></div>
					<div>${__("Website")}: <span dir="ltr">${esc(url)}</span></div>
					<div>${__("Login")}: <b dir="ltr">${esc(login)}</b></div>
					<div>${__("Password")}: <b dir="ltr" style="font-family:monospace">${esc(password)}</b></div>
				</div>`;
			const d = new frappe.ui.Dialog({
				title: __("Patient Portal Login"),
				fields: [
					{ fieldtype: "HTML", options: slip },
					{ fieldtype: "HTML", options: `<p class="text-muted small">${__("Give this to the patient now. The password is not shown again.")}</p>` },
				],
				primary_action_label: __("Print"),
				primary_action() {
					const w = window.open("", "_blank");
					w.document.write(`<html dir="rtl"><body onload="window.print()">${slip}</body></html>`);
					w.document.close();
				},
			});
			d.show();
		});
}

// Files that may be the same person (Arabic spellings matched), with "Merge Into This File" for
// a Healthcare Administrator: everything of the other file moves here and the other is removed.
function shifa_duplicate_files(frm) {
	frappe.call("shifa.reception.duplicates.get_duplicates", { patient: frm.doc.name }).then((r) => {
		const rows = r.message || [];
		if (!rows.length) return;
		frm.dashboard.set_headline_alert(
			__("This patient may have another file ({0}).", [rows.length]) +
				` <a class="shifa-show-duplicates">${__("Show")}</a>`,
			"orange"
		);
		frm.dashboard.wrapper.find(".shifa-show-duplicates").on("click", () => show_duplicates(frm, rows));
		frm.add_custom_button(__("Possible Duplicates"), () => show_duplicates(frm, rows), __("Actions"));
	});
}

function show_duplicates(frm, rows) {
	const esc = frappe.utils.escape_html;
	const can_merge = frappe.user.has_role("Healthcare Administrator") || frappe.user.has_role("System Manager");
	const body = rows
		.map(
			(row) => `<tr>
				<td><a href="/desk/patient/${encodeURIComponent(row.name)}">${esc(row.patient_name || row.name)}</a></td>
				<td>${esc(row.shifa_file_number || "")}</td>
				<td>${row.dob ? frappe.datetime.str_to_user(row.dob) : ""}</td>
				<td dir="ltr">${esc(row.mobile || "")}</td>
				<td>${esc(row.shifa_mother_name || "")}</td>
				<td>${can_merge ? `<button class="btn btn-xs btn-danger shifa-merge" data-name="${esc(row.name)}">${__("Merge Into This File")}</button>` : ""}</td>
			</tr>`
		)
		.join("");
	const d = new frappe.ui.Dialog({
		title: __("Possible Duplicates"),
		size: "extra-large",
		fields: [
			{
				fieldtype: "HTML",
				options: `<table class="table table-sm table-bordered"><thead><tr>
					<th>${__("Patient Name")}</th><th>${__("File Number")}</th><th>${__("Date of Birth")}</th>
					<th>${__("Mobile")}</th><th>${__("Mother's Name")}</th><th></th>
				</tr></thead><tbody>${body}</tbody></table>`,
			},
		],
	});
	d.$wrapper.find(".shifa-merge").on("click", (event) => {
		const other = event.currentTarget.dataset.name;
		frappe.confirm(
			__("Move every visit, invoice, test and admission of {0} to this file and delete {0}? This cannot be undone.", [other]),
			() =>
				frappe
					.call({
						method: "shifa.reception.duplicates.merge_patients",
						args: { keep: frm.doc.name, merge: other },
						freeze: true,
						freeze_message: __("Merging Patient Files..."),
					})
					.then(() => {
						d.hide();
						frappe.show_alert({ message: __("Patient files merged"), indicator: "green" });
						frm.reload_doc();
					})
		);
	});
	d.show();
}
