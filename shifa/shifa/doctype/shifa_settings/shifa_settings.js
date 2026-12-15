frappe.ui.form.on("Shifa Settings", {
	refresh(frm) {
		if (frm.doc.rate_date) {
			frm.set_intro(__("Last exchange rate update: {0}", [frappe.datetime.str_to_user(frm.doc.rate_date)]));
		}
		if (frappe.user.has_role("System Manager")) {
			frm.add_custom_button(__("Load Demo Hospital"), () => shifa_load_demo());
		}
	},
});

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
