frappe.ui.form.on("Shifa Settings", {
	refresh(frm) {
		if (frm.doc.rate_date) {
			frm.set_intro(__("Last exchange rate update: {0}", [frappe.datetime.str_to_user(frm.doc.rate_date)]));
		}
		if (frappe.user.has_role("System Manager")) {
			frm.add_custom_button(__("Load Starter Lists"), () => shifa_load_starter_pack());
			frm.add_custom_button(__("Load Demo Hospital"), () => shifa_load_demo());
			frm.add_custom_button(__("Clear Patients and Transactions"), () => shifa_clear_data());
			frm.add_custom_button(__("Lab Interface Token"), () => shifa_generate_token("lab"), __("Generate Token"));
			frm.add_custom_button(__("Radiology API Token"), () => shifa_generate_token("radiology"), __("Generate Token"));
		}
	},
});

// A new token for the lab bridge or the PACS, shown once to copy there; the old one stops working.
function shifa_generate_token(kind) {
	frappe.confirm(__("A new token replaces the current one, which stops working. Continue?"), () =>
		frappe.call({ method: "shifa.connect.api_auth.generate_token", args: { kind }, freeze: true }).then((r) => {
			frappe.msgprint({
				title: __("Copy the token now"),
				message: `<p>${__("It is not shown again.")}</p><pre dir="ltr" style="user-select:all">${frappe.utils.escape_html(r.message)}</pre>`,
			});
			cur_frm.reload_doc();
		})
	);
}

// Common lab tests, imaging exams, medicines and operations, with starting prices. Records the
// hospital already has are left as they are.
function shifa_load_starter_pack() {
	frappe.confirm(
		__("This adds the common lab tests, imaging exams, medicines and operations with starting prices. Anything already on the site is left as it is. Continue?"),
		() => {
			frappe.realtime.off("shifa_starter_pack_loaded");
			frappe.realtime.on("shifa_starter_pack_loaded", (data) => {
				frappe.realtime.off("shifa_starter_pack_loaded");
				frappe.hide_progress();
				if (data.error) {
					frappe.msgprint({ title: __("Starter lists were not loaded"), indicator: "red", message: `<pre>${frappe.utils.escape_html(data.error)}</pre>` });
					return;
				}
				const titles = { lab_tests: __("Lab Tests"), imaging: __("Imaging Exams"), medications: __("Medicines"), operations: __("Operations") };
				const rows = Object.entries(data.summary || {})
					.map(([key, r]) => `<tr><td>${titles[key] || key}</td><td>${r.added}</td><td>${r.existing}</td><td>${r.failed}</td></tr>`)
					.join("");
				frappe.msgprint({
					title: __("Starter lists are ready"),
					indicator: "green",
					message: `<table class="table table-bordered"><thead><tr><th></th><th>${__("Added")}</th><th>${__("Already There")}</th><th>${__("Failed")}</th></tr></thead><tbody>${rows}</tbody></table>
						<p>${__("Check the prices before the first patient: report Items Without Price.")}</p>`,
				});
			});
			frappe.call({ method: "shifa.setup.starter_pack.start" }).then(() => {
				frappe.show_progress(__("Loading starter lists"), 1, 2, __("This takes a few minutes..."));
			});
		}
	);
}

function shifa_load_demo() {
	frappe.confirm(
		__("This fills the site with demo doctors, staff logins, wards, medicines and today's patients, to show the system to a customer. Use it on a separate demo site only. Continue?"),
		() => {
			frappe.realtime.off("shifa_demo_loaded");
			frappe.realtime.on("shifa_demo_loaded", (data) => {
				frappe.realtime.off("shifa_demo_loaded");
				frappe.hide_progress();
				if (data.error) {
					frappe.msgprint({ title: __("Demo data was not loaded"), indicator: "red", message: `<pre>${frappe.utils.escape_html(data.error)}</pre>` });
					return;
				}
				const rows = (data.logins || [])
					.map((l) => `<tr><td>${frappe.utils.escape_html(l.name)}</td><td>${frappe.utils.escape_html(__(l.job))}</td><td dir="ltr"><b>${frappe.utils.escape_html(l.username)}</b></td><td dir="ltr"><code>${frappe.utils.escape_html(l.password)}</code></td></tr>`)
					.join("");
				frappe.msgprint({
					title: __("Demo hospital is ready"),
					indicator: "green",
					wide: true,
					message: `<p>${__("Staff logins (the password is shown once, write it down):")}</p>
						<table class="table table-bordered"><thead><tr><th>${__("Name")}</th><th>${__("Job")}</th><th>${__("Username")}</th><th>${__("Password")}</th></tr></thead><tbody>${rows}</tbody></table>
						<p><a href="/waiting-room" target="_blank">${__("Open the waiting-room screen")}</a></p>`,
				});
			});
			frappe.call({ method: "shifa.setup.demo.start_demo" }).then(() => {
				frappe.show_progress(__("Loading demo hospital"), 1, 2, __("This takes a few minutes..."));
			});
		}
	);
}

function shifa_clear_data() {
	const confirm_word = "تصفير";
	const d = new frappe.ui.Dialog({
		title: __("Clear Patients and Transactions"),
		fields: [
			{
				fieldtype: "HTML",
				options: `<p>${__("This deletes every patient and everything recorded for them: appointments, visits, lab tests, admissions, invoices, payments, journal entries, stock movements and payroll runs. Numbering starts again from 1.")}</p>
					<p>${__("It keeps the setup: doctors, staff and their logins, wards and beds, items, medicines, prices, accounts and settings.")}</p>
					<p>${__("A database backup is taken first. Use it to start real work after testing, never on a hospital that is already working.")}</p>`,
			},
			{ fieldtype: "Data", fieldname: "confirm", label: __("Type {0} to confirm", [confirm_word]), reqd: 1 },
		],
		primary_action_label: __("Clear Now"),
		primary_action(values) {
			if ((values.confirm || "").trim() !== confirm_word) {
				frappe.msgprint(__("Type {0} to confirm.", [confirm_word]));
				return;
			}
			d.hide();
			frappe.realtime.off("shifa_data_cleared");
			frappe.realtime.on("shifa_data_cleared", (data) => {
				frappe.realtime.off("shifa_data_cleared");
				frappe.hide_progress();
				if (data.error) {
					frappe.msgprint({ title: __("Nothing was deleted"), indicator: "red", message: `<pre>${frappe.utils.escape_html(data.error)}</pre>` });
					return;
				}
				const rows = Object.entries(data.deleted || {})
					.map(([doctype, count]) => `<tr><td>${frappe.utils.escape_html(__(doctype))}</td><td>${count}</td></tr>`)
					.join("");
				frappe.msgprint({
					title: __("Patients and transactions cleared"),
					indicator: "green",
					message: `<p>${__("Backup taken before clearing:")} <code dir="ltr">${frappe.utils.escape_html(data.backup || "")}</code></p>
						<table class="table table-bordered"><tbody>${rows}</tbody></table>`,
				});
			});
			frappe.call({ method: "shifa.setup.clear_data.start_clear", args: { confirm: values.confirm } }).then(() => {
				frappe.show_progress(__("Clearing patients and transactions"), 1, 2, __("This takes a few minutes..."));
			});
		},
	});
	d.get_primary_btn().removeClass("btn-primary").addClass("btn-danger");
	d.show();
}
