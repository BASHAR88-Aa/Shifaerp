// Patient wristbands and barcode scanning.
//
// A USB barcode scanner types the code like a very fast keyboard and presses Enter. When a scan
// arrives while no field is being typed in, Shifa finds what it belongs to: a wristband opens the
// patient's card, a sample label opens its lab test. Keys are read by their position on the
// keyboard, so a scan still reads right while the keyboard is switched to Arabic.
frappe.provide("shifa");

shifa.WRISTBAND_FORMAT = "Shifa Wristband";
shifa.SAMPLE_LABEL_FORMAT = "Shifa Sample Label";

shifa.open_print = function (doctype, name, print_format) {
	const params = new URLSearchParams({
		doctype,
		name,
		format: print_format,
		no_letterhead: 1,
		trigger_print: 1,
		_lang: frappe.boot.lang || "ar",
	});
	window.open(`/printview?${params.toString()}`, "_blank");
};

shifa.print_wristband = (patient) => shifa.open_print("Patient", patient, shifa.WRISTBAND_FORMAT);
shifa.print_sample_label = (sample) => shifa.open_print("Sample Collection", sample, shifa.SAMPLE_LABEL_FORMAT);

// ---------------------------------------------------------------- reading the scanner

shifa.scanner = {
	MAX_GAP_MS: 50, // a scanner sends keys a few milliseconds apart; people type far slower
	MIN_LENGTH: 4,
	keys: [],
	last: 0,
	start_value: null,

	// The character a key stands for on an English keyboard, whatever layout is active.
	char_for(e) {
		const code = e.code || "";
		if (/^Key[A-Z]$/.test(code)) {
			const upper = e.shiftKey !== (e.getModifierState && e.getModifierState("CapsLock"));
			return upper ? code[3] : code[3].toLowerCase();
		}
		if (/^Digit[0-9]$/.test(code) && !e.shiftKey) return code[5];
		if (/^Numpad[0-9]$/.test(code)) return code[6];
		const symbols = {
			Minus: e.shiftKey ? "_" : "-",
			NumpadSubtract: "-",
			Period: ".",
			NumpadDecimal: ".",
			Slash: "/",
			NumpadDivide: "/",
			Space: " ",
		};
		if (code in symbols) return symbols[code];
		// No physical key code (some virtual keyboards): fall back to the typed character.
		if (!code && e.key && e.key.length === 1) return e.key;
		return null;
	},

	is_editable(el) {
		if (!el || el === document.body) return false;
		if (el.isContentEditable) return true;
		const tag = el.tagName;
		if (tag === "TEXTAREA" || tag === "SELECT") return true;
		if (tag !== "INPUT") return false;
		return !["button", "checkbox", "radio", "submit", "reset", "file", "range", "color"].includes(el.type);
	},

	// Where the scan was going decides what happens with it.
	kind_of(el) {
		if (!this.is_editable(el)) return "page";
		if (el.hasAttribute("data-shifa-scan")) return "scan-box";
		if (el.id === "navbar-search" || $(el).closest(".search-bar").length) return "search";
		if (el.getAttribute("data-fieldtype") === "Link" && el.getAttribute("data-target") === "Patient") return "patient-field";
		return "other-field"; // e.g. an item barcode field in the pharmacy: leave it alone
	},

	on_keydown(e) {
		if (e.ctrlKey || e.altKey || e.metaKey || e.isComposing) return;
		const now = performance.now();
		if (now - this.last > this.MAX_GAP_MS) {
			this.keys = [];
			this.start_value = e.target && "value" in e.target ? e.target.value : null;
		}
		this.last = now;

		if (e.key === "Enter" || e.key === "Tab" || e.code === "NumpadEnter") {
			const code = this.keys.join("").trim();
			this.keys = [];
			if (code.length < this.MIN_LENGTH) return;
			const target = e.target;
			const kind = this.kind_of(target);
			if (kind === "other-field") return;
			e.preventDefault();
			e.stopPropagation();
			this.finish(code, target, kind);
			return;
		}
		if (["Shift", "CapsLock"].includes(e.key)) return;
		const ch = this.char_for(e);
		if (ch === null) {
			this.keys = [];
			return;
		}
		this.keys.push(ch);
	},

	finish(code, target, kind) {
		if (kind === "patient-field") {
			// Replace whatever the keyboard layout made of it with the real patient ID.
			$(target).val(code).trigger("input").trigger("change");
			target.blur();
			return;
		}
		if (kind === "search" || kind === "scan-box") {
			target.value = this.start_value || "";
			$(target).trigger("input");
			target.blur();
		}
		shifa.scan(code);
	},
};

$(document).on("app_ready", () => {
	if (shifa.scanner.__listening) return;
	shifa.scanner.__listening = true;
	// Capture phase: see the keys before Frappe's own shortcuts and the search bar do.
	document.addEventListener("keydown", (e) => shifa.scanner.on_keydown(e), true);
});

// ---------------------------------------------------------------- what a scan opens

shifa.scan = function (code) {
	code = (code || "").trim();
	if (!code) return;
	return frappe
		.call({ method: "shifa.barcode.scan", args: { code }, freeze: true, freeze_message: __("Finding {0}", [code]) })
		.then((r) => {
			const res = r.message;
			if (!res) return;
			if (res.open) {
				if (res.open.name) {
					frappe.set_route("Form", res.open.doctype, res.open.name);
				} else {
					frappe.route_options = res.open.filters;
					frappe.set_route("List", res.open.doctype);
				}
				frappe.show_alert({ message: __("Scanned: {0}", [res.name]), indicator: "green" }, 3);
				return;
			}
			if (res.card) shifa.show_patient_card(res.card);
		});
};

// Typed in by hand, for a wristband that will not scan.
shifa.scan_prompt = function () {
	const d = new frappe.ui.Dialog({
		title: __("Scan Wristband"),
		fields: [
			{
				fieldname: "code",
				fieldtype: "Data",
				label: __("Patient ID or sample number"),
				description: __("Scan the barcode or type the number, then press Enter."),
			},
		],
		primary_action_label: __("Open"),
		primary_action({ code }) {
			d.hide();
			shifa.scan(code);
		},
	});
	d.show();
	d.fields_dict.code.$input.attr("data-shifa-scan", "1");
};

// Sections of the card, and the screen where each one comes first.
shifa.CARD_SECTIONS = {
	emergency: { label: "Emergency", icon: "siren" },
	lab: { label: "Laboratory", icon: "flask-conical", new_label: "New Lab Test", new_doctype: "Lab Test" },
	imaging: { label: "Radiology", icon: "scan-line" },
	medication: { label: "Medicines", icon: "pill", new_label: "Dispense / Sell", new_doctype: "Sales Invoice" },
	encounters: { label: "Doctor Visits", icon: "stethoscope", new_label: "New Encounter", new_doctype: "Patient Encounter" },
	invoices: { label: "Unpaid Invoices", icon: "receipt", new_label: "New Invoice", new_doctype: "Sales Invoice" },
};

shifa.DEPARTMENT_ORDER = {
	Laboratory: ["lab"],
	Radiology: ["imaging"],
	Pharmacy: ["medication", "invoices"],
	Wards: ["medication", "lab", "imaging"],
	"Emergency Room": ["emergency", "lab", "imaging"],
	"Doctor Clinic": ["encounters", "lab", "imaging", "medication"],
	Cashier: ["invoices"],
	Reception: ["invoices", "encounters"],
};

shifa.DOCTYPE_DEPARTMENT = {
	"Lab Test": "Laboratory",
	"Sample Collection": "Laboratory",
	Observation: "Radiology",
	"Service Request": "Radiology",
	"Medication Request": "Pharmacy",
	"Inpatient Record": "Wards",
	"Nursing Task": "Wards",
	"Emergency Record": "Emergency Room",
	"Patient Encounter": "Doctor Clinic",
	"Patient Appointment": "Reception",
	Patient: "Reception",
	"Sales Invoice": "Cashier",
	"Payment Entry": "Cashier",
};

shifa.current_department = function () {
	const route = frappe.get_route() || [];
	if (route[0] === "Workspaces") return route[1];
	if (route[0] === "Form" || route[0] === "List") return shifa.DOCTYPE_DEPARTMENT[route[1]];
	return null;
};

shifa.show_patient_card = function ({ patient: p, sections }) {
	const esc = frappe.utils.escape_html;
	const first = shifa.DEPARTMENT_ORDER[shifa.current_department()] || [];
	const order = [...first, ...Object.keys(shifa.CARD_SECTIONS).filter((k) => !first.includes(k))];

	const facts = [
		p.age && `<span>${__("Age")}: <b>${esc(p.age)}</b></span>`,
		p.sex && `<span>${esc(p.sex)}</span>`,
		p.blood_group && `<span>${__("Blood Group")}: <b dir="ltr">${esc(p.blood_group)}</b></span>`,
		p.national_id && `<span>${__("National ID")}: <b dir="ltr">${esc(p.national_id)}</b></span>`,
	]
		.filter(Boolean)
		.join("");
	const adm = p.admission || {};
	const admission = adm.name
		? `<a class="shifa-card-admission" data-doctype="Inpatient Record" data-name="${esc(adm.name)}">
				${frappe.utils.icon("bed", "sm")}
				${__("Admitted")}${adm.ward ? ` · ${esc(adm.ward)}` : ""}${adm.bed ? ` · ${__("Bed")} ${esc(adm.bed)}` : ""}
				${p.admitted_on ? ` · <span dir="ltr">${esc(p.admitted_on)}</span>` : ""}
			</a>`
		: "";
	const allergy = p.allergies ? `<div class="shifa-card-allergy">${__("Allergy")}: ${esc(p.allergies)}</div>` : "";

	const blocks = order
		.filter((key) => key in sections)
		.map((key) => {
			const meta = shifa.CARD_SECTIONS[key];
			const items = sections[key] || [];
			const rows = items.length
				? items
						.map(
							(it) => `
						<a class="shifa-card-item" data-doctype="${esc(it.doctype)}" data-name="${esc(it.name)}">
							<span class="shifa-card-item-title">${esc(it.title)}</span>
							<span class="shifa-card-item-sub" dir="auto">${esc(it.subtitle || "")}</span>
							${it.status ? `<span class="indicator-pill ${esc(it.color)}">${esc(it.status)}</span>` : ""}
						</a>`
						)
						.join("")
				: `<div class="shifa-card-none">${__("Nothing here")}</div>`;
			const add =
				meta.new_doctype && frappe.model.can_create(meta.new_doctype)
					? `<button class="btn btn-xs btn-default" data-new="${esc(meta.new_doctype)}">+ ${__(meta.new_label)}</button>`
					: "";
			return `
				<div class="shifa-card-section">
					<div class="shifa-card-section-head">
						<span>${frappe.utils.icon(meta.icon, "sm")} ${__(meta.label)}</span>${add}
					</div>
					${rows}
				</div>`;
		})
		.join("");

	if (shifa.card_dialog) shifa.card_dialog.hide();
	const d = new frappe.ui.Dialog({ title: __("Patient Card"), size: "large" });
	shifa.card_dialog = d;
	d.$body.html(`
		<div class="shifa-card" dir="rtl">
			<div class="shifa-card-head">
				<div>
					<div class="shifa-card-name">${esc(p.patient_name || p.patient)}</div>
					${p.file_number ? `<div class="shifa-card-id">${__("File Number")}: <b dir="ltr">${esc(p.file_number)}</b></div>` : ""}
					<div class="shifa-card-facts">${facts}</div>
					${admission}
				</div>
				<div class="shifa-card-actions">
					<button class="btn btn-sm btn-primary" data-action="file">${__("Patient File")}</button>
					<button class="btn btn-sm btn-default" data-action="history">${__("Patient History")}</button>
					<button class="btn btn-sm btn-default" data-action="wristband">${frappe.utils.icon("printer", "sm")} ${__("Print Wristband")}</button>
				</div>
			</div>
			${allergy}
			<div class="shifa-card-sections">${blocks}</div>
		</div>`);

	const go = (fn) => {
		d.hide();
		fn();
	};
	d.$body.on("click", "[data-doctype]", function () {
		const { doctype, name } = this.dataset;
		go(() => frappe.set_route("Form", doctype, name));
	});
	d.$body.on("click", "[data-new]", function () {
		const doctype = this.dataset.new;
		go(() => frappe.new_doc(doctype, { patient: p.patient }));
	});
	d.$body.on("click", "[data-action]", function () {
		const action = this.dataset.action;
		if (action === "wristband") return shifa.print_wristband(p.patient);
		if (action === "file") return go(() => frappe.set_route("Form", "Patient", p.patient));
		if (action === "history")
			return go(() => {
				frappe.route_options = { patient: p.patient };
				frappe.set_route("patient_history");
			});
	});
	d.show();
	return d;
};

// Ctrl+Shift+B: type a wristband number by hand.
$(document).on("app_ready", () => {
	frappe.ui.keys.add_shortcut({
		shortcut: "ctrl+shift+b",
		action: () => shifa.scan_prompt(),
		description: __("Scan Wristband"),
		ignore_inputs: true,
	});
});
