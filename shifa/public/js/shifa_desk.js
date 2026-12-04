// Desk touches for Shifa's department screens: workspace shortcuts show their icon in a tinted badge.
$(document).on("app_ready", () => {
	const factory = frappe.widget && frappe.widget.widget_factory;
	const Shortcut = factory && factory.shortcut;
	if (!Shortcut || Shortcut.__shifa_icons) return;

	class ShifaShortcut extends Shortcut {
		set_actions() {
			super.set_actions();
			if (this.in_customize_mode || !this.icon || this.widget.find(".shifa-shortcut-icon").length) return;
			$(`<span class="shifa-shortcut-icon" aria-hidden="true">${frappe.utils.icon(this.icon, "md")}</span>`).prependTo(
				this.widget.find(".widget-label")
			);
			this.widget.addClass("shifa-has-icon");
		}
	}
	ShifaShortcut.__shifa_icons = true;
	factory.shortcut = ShifaShortcut;
});

// Kanban column headers show the raw status value; show it in the user's language instead.
$(document).on("app_ready", () => {
	if (!window.MutationObserver || frappe.boot.lang === "en") return;
	// The doctype is passed as context, so a status can read differently on each board.
	const translate = (root) => {
		root.querySelectorAll?.(".kn-column-title:not([data-shifa-translated])").forEach((el) => {
			el.setAttribute("data-shifa-translated", "1");
			const value = el.textContent.trim();
			if (value) el.textContent = __(value, null, frappe.get_route()[1]);
		});
	};
	new MutationObserver((mutations) => {
		for (const m of mutations) m.addedNodes.forEach((node) => node.nodeType === 1 && translate(node));
	}).observe(document.body, { childList: true, subtree: true });
});

// The login slip handed to a staff member, from the users list or a user's form.
window.shifa_staff_slip = function (full_name, job, { login, password }) {
	const esc = frappe.utils.escape_html;
	const slip = `
		<div dir="rtl" style="font-size:15px; line-height:2">
			<div><b>${esc(full_name)}</b> (${esc(job)})</div>
			<div>${__("Website")}: <span dir="ltr">${esc(window.location.origin)}</span></div>
			<div>${__("Login")}: <b dir="ltr">${esc(login)}</b></div>
			<div>${__("Password")}: <b dir="ltr" style="font-family:monospace">${esc(password)}</b></div>
		</div>`;
	const d = new frappe.ui.Dialog({
		title: __("Staff Login"),
		fields: [
			{ fieldtype: "HTML", options: slip },
			{
				fieldtype: "HTML",
				options: `<p class="text-muted small">${__("Give this to the staff member now. The password is not shown again. They can change it from My Settings.")}</p>`,
			},
		],
		primary_action_label: __("Print"),
		primary_action() {
			const w = window.open("", "_blank");
			w.document.write(`<html dir="rtl"><body onload="window.print()">${slip}</body></html>`);
			w.document.close();
		},
	});
	d.show();
};

// A sidebar link of type URL always opens in a new browser tab, even when it points inside the
// desk (the Appointments Board and the other boards). Open those in place, like every other link.
document.addEventListener(
	"click",
	(event) => {
		const anchor = event.target.closest?.('.body-sidebar a.item-anchor[data-link-type="URL"][href^="/desk/"]');
		if (!anchor || event.ctrlKey || event.metaKey || event.shiftKey || event.button !== 0) return;
		event.preventDefault();
		frappe.set_route(decodeURI(anchor.getAttribute("href")));
	},
	true
);
