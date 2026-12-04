// The hospital home: one tile per department the user can work in, and today's numbers.
frappe.pages["hospital"].on_page_load = function (wrapper) {
	frappe.ui.make_app_page({ parent: wrapper, title: __("Hospital"), single_column: true });
	const home = new ShifaHome(wrapper);
	$(wrapper).on("show", () => home.refresh());
};

class ShifaHome {
	constructor(wrapper) {
		this.page = wrapper.page;
		this.$body = $(`<div class="shifa-home"></div>`).appendTo(this.page.main);
	}

	refresh() {
		frappe.call("shifa.home.get_home").then((r) => this.render(r.message || {}));
	}

	render({ departments = [], stats = [] }) {
		const user = frappe.boot.user;
		const first_name = (user.first_name || frappe.session.user_fullname || "").split(" ")[0];
		const today = frappe.datetime.str_to_user(frappe.datetime.get_today());
		const tiles = departments
			.map(
				(d) => `
				<a class="shifa-tile" href="${d.route}">
					<span class="shifa-tile-icon" style="background:${d.color}">${frappe.utils.icon(d.icon, "lg")}</span>
					<span class="shifa-tile-label">${__(d.label)}</span>
				</a>`
			)
			.join("");
		const numbers = stats
			.map(
				(s) => `
				<a class="shifa-stat" href="${s.route}">
					<span class="shifa-stat-label">${__(s.label)}</span>
					<span class="shifa-stat-value">${frappe.utils.escape_html(String(s.value))}</span>
				</a>`
			)
			.join("");
		this.$body.html(`
			<div class="shifa-home-head">
				<h1>${__("Welcome, {0}", [frappe.utils.escape_html(first_name)])}</h1>
				<p>${today}</p>
			</div>
			${
				frappe.model.can_read("Patient")
					? `<label class="shifa-scan-box">${frappe.utils.icon("scan-barcode", "md")}
						<input type="text" data-shifa-scan="1" autocomplete="off"
							placeholder="${__("Scan a wristband or type the patient ID, then press Enter")}"></label>`
					: ""
			}
			${numbers ? `<div class="shifa-stats">${numbers}</div>` : ""}
			<div class="shifa-tiles">${tiles}</div>
			${departments.length ? "" : `<p class="shifa-empty">${__("You do not have access to any hospital department yet.")}</p>`}
		`);
		// Typed by hand (a scan is caught before it gets here, see shifa_scan.js).
		this.$body.find("[data-shifa-scan]").on("keydown", (e) => {
			if (e.key === "Enter" && e.target.value.trim()) {
				shifa.scan(e.target.value);
				e.target.value = "";
			}
		});
	}
}
