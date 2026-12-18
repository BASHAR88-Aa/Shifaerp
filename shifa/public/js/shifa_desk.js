// Central Kurdish (Sorani, "ckb") is written right to left, like Arabic; Frappe only knows ar, he, fa
// and ps (see shifa/kurdish.py for the server side).
if (frappe.utils) {
	frappe.utils.is_rtl = (lang = null) => ["ar", "he", "fa", "ps", "ckb"].includes(lang || frappe.boot.lang);
}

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

// Kanban column headers and the form history show raw status values; show them in the user's
// language instead.
$(document).on("app_ready", () => {
	if (!window.MutationObserver || frappe.boot.lang === "en") return;
	// The doctype is passed as context, so a status can read differently on each board.
	const translate = (root) => {
		root.querySelectorAll?.(".kn-column-title:not([data-shifa-translated])").forEach((el) => {
			el.setAttribute("data-shifa-translated", "1");
			const value = el.textContent.trim();
			if (value) el.textContent = __(value, null, frappe.get_route()[1]);
		});
		// Healthcare's "Get Items From" windows print their empty state in English.
		root.querySelectorAll?.(".multiselect-empty-state p:not([data-shifa-translated])").forEach((el) => {
			el.setAttribute("data-shifa-translated", "1");
			const value = el.textContent.trim();
			if (value) el.textContent = __(value);
		});
		// The form's history prints the old and new values as stored: "from Admission Scheduled to Admitted".
		root.querySelectorAll?.(".timeline-content b:not([data-shifa-translated])").forEach((el) => {
			el.setAttribute("data-shifa-translated", "1");
			const value = el.textContent.trim();
			if (value && /^[A-Za-z][A-Za-z ]+$/.test(value)) el.textContent = __(value);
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

// Healthcare groups some form buttons under a raw "Create" label, next to the translated
// "إنشاء" group, so two menus appeared on the inpatient record. Translate the group name.
$(document).on("app_ready", () => {
	const Form = frappe.ui.form.Form;
	if (!Form || Form.prototype.__shifa_groups) return;
	Form.prototype.__shifa_groups = true;
	const add_custom_button = Form.prototype.add_custom_button;
	Form.prototype.add_custom_button = function (label, fn, group) {
		return add_custom_button.call(this, label, fn, group ? __(group) : group);
	};
});

// The date picker's own words ("Today", month names) in Arabic; Frappe ships only English.
$(document).on("app_ready", () => {
	if (!$.fn.datepicker?.language || $.fn.datepicker.language.ar) return;
	// The picker reads the user's own language, which is empty for staff on the site's (Arabic) default.
	if (frappe.boot.user && !frappe.boot.user.language) frappe.boot.user.language = frappe.boot.lang;
	$.fn.datepicker.language.ar = {
		days: ["الأحد", "الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت"],
		daysShort: ["أحد", "اثنين", "ثلاثاء", "أربعاء", "خميس", "جمعة", "سبت"],
		daysMin: ["ح", "ن", "ث", "ر", "خ", "ج", "س"],
		months: ["كانون الثاني", "شباط", "آذار", "نيسان", "أيار", "حزيران", "تموز", "آب", "أيلول", "تشرين الأول", "تشرين الثاني", "كانون الأول"],
		monthsShort: ["ك2", "شباط", "آذار", "نيسان", "أيار", "حزيران", "تموز", "آب", "أيلول", "ت1", "ت2", "ك1"],
		today: "اليوم",
		clear: "مسح",
		dateFormat: "dd-mm-yyyy",
		timeFormat: "hh:ii",
		firstDay: 6,
	};
});

// Healthcare's Lab Test Report shows each test's status in English ("Completed").
$(document).on("app_ready", () => {
	frappe.provide("frappe.query_reports");
	if (Object.getOwnPropertyDescriptor(frappe.query_reports, "Lab Test Report")?.set) return;
	let settings = frappe.query_reports["Lab Test Report"];
	Object.defineProperty(frappe.query_reports, "Lab Test Report", {
		configurable: true,
		get: () => settings,
		set(value) {
			const formatter = value?.formatter;
			if (value) {
				value.formatter = function (cell, row, column, data, default_formatter) {
					if (column.fieldname === "status" && cell) cell = __(cell);
					return formatter ? formatter.call(this, cell, row, column, data, default_formatter) : default_formatter(cell, row, column, data);
				};
			}
			settings = value;
		},
	});
});

// Healthcare builds some windows with an untranslated title ("Patient Admission",
// "Inpatient Discharge").
$(document).on("app_ready", () => {
	const Dialog = frappe.ui.Dialog;
	if (!Dialog || Dialog.prototype.__shifa_titles || frappe.boot.lang === "en") return;
	Dialog.prototype.__shifa_titles = true;
	const show = Dialog.prototype.show;
	Dialog.prototype.show = function (...args) {
		if (this.title && /[A-Za-z]/.test(this.title)) this.set_title(__(this.title));
		return show.apply(this, args);
	};
});
