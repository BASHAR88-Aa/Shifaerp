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
