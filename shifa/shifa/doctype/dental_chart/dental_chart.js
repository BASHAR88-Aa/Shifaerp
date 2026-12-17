// The FDI dental chart: each tooth coloured by its latest condition, a red frame on teeth with
// treatment planned. Click a tooth to record its condition (with the surfaces) or plan a procedure.
frappe.ui.form.on("Dental Chart", {
	refresh(frm) {
		shifa.dental.render_chart(frm);
		if (frm.is_new()) return;
		frm.add_custom_button(__("Dental Treatment Plan"), () => shifa.dental_plan(frm.doc.patient));
		frm.add_custom_button(__("Treatment Plans"), () => frappe.set_route("List", "Dental Treatment Plan", { patient: frm.doc.patient }));
	},
	dentition: (frm) => shifa.dental.render_chart(frm),
	conditions_remove: (frm) => shifa.dental.render_chart(frm),
});

frappe.ui.form.on("Dental Tooth Condition", {
	tooth: (frm) => shifa.dental.render_chart(frm),
	condition: (frm) => shifa.dental.render_chart(frm),
	date: (frm) => shifa.dental.render_chart(frm),
});

frappe.provide("shifa.dental");

shifa.dental.state = function (frm) {
	const rows = [...(frm.doc.conditions || [])].sort((a, b) =>
		(a.date || "") === (b.date || "") ? a.idx - b.idx : (a.date || "") < (b.date || "") ? -1 : 1
	);
	const state = {};
	rows.forEach((row) => row.tooth && (state[row.tooth] = row));
	return state;
};

shifa.dental.render_chart = function (frm) {
	const meta = (frm.doc.__onload || {}).chart;
	const wrapper = frm.fields_dict.chart_html && frm.fields_dict.chart_html.$wrapper;
	if (!meta || !wrapper) return;
	const esc = frappe.utils.escape_html;
	const state = shifa.dental.state(frm);
	const planned = new Set(meta.planned || []);
	const cell = (code) => {
		code = String(code);
		const row = state[code];
		const key = row ? row.condition : "Sound";
		const title = `${meta.names[code] || code}: ${__(key)}${row && row.surfaces ? ` (${row.surfaces})` : ""}`;
		const color = meta.dark.includes(key) ? "#fff" : "#2c3e50";
		const border = planned.has(code) ? "3px solid #e74c3c" : "1px solid #95a5a6";
		const strike = key === "Missing" ? "text-decoration:line-through;" : "";
		return `<td class="shifa-tooth" data-tooth="${code}" title="${esc(title)}" style="cursor:pointer;width:38px;height:42px;text-align:center;background:${meta.colors[key]};color:${color};border:${border};border-radius:6px;font-weight:600;${strike}">${code}${row && row.surfaces ? `<div style="font-size:9px;font-weight:400">${esc(row.surfaces)}</div>` : ""}</td>`;
	};
	const line = (codes) => {
		const half = codes.length / 2;
		return `<tr>${codes.slice(0, half).map(cell).join("")}<td style="width:10px;border-left:2px solid #2c3e50"></td>${codes.slice(half).map(cell).join("")}</tr>`;
	};
	const dentition = frm.doc.dentition || "Permanent Teeth";
	const rows = [];
	const gap = `<tr><td colspan="17" style="height:8px"></td></tr>`;
	if (dentition !== "Permanent Teeth") rows.push(line(meta.rows.upper_primary), gap);
	if (dentition !== "Primary Teeth") {
		rows.push(line(meta.rows.upper), `<tr><td colspan="17" style="height:6px;border-bottom:2px solid #2c3e50"></td></tr>`, gap, line(meta.rows.lower));
	}
	if (dentition !== "Permanent Teeth") rows.push(gap, line(meta.rows.lower_primary));
	if (dentition === "Primary Teeth") rows.splice(2, 0, `<tr><td colspan="17" style="height:6px;border-bottom:2px solid #2c3e50"></td></tr>`);
	const swatch = (bg, label, border) =>
		`<span style="display:inline-block;margin:2px 10px 2px 0"><span style="display:inline-block;width:12px;height:12px;border:${border || "1px solid #95a5a6"};background:${bg};vertical-align:middle"></span> ${esc(label)}</span>`;
	const legend =
		Object.entries(meta.colors).map(([key, bg]) => swatch(bg, __(key))).join("") +
		swatch("#fff", __("Treatment planned"), "3px solid #e74c3c");
	wrapper.html(`<div dir="ltr" style="overflow-x:auto"><div class="text-muted small text-center">${__("Patient's right")} ⟵ ⟶ ${__("Patient's left")}</div>
		<table style="border-collapse:separate;border-spacing:3px;margin:auto">${rows.join("")}</table></div>
		<div class="small mt-2" dir="auto">${legend}</div>`);
	if (!frm.is_new()) wrapper.find(".shifa-tooth").on("click", (e) => shifa.dental.tooth_dialog(frm, String($(e.currentTarget).data("tooth"))));
};

shifa.dental.tooth_dialog = function (frm, tooth) {
	const meta = frm.doc.__onload.chart;
	const current = shifa.dental.state(frm)[tooth];
	const d = new frappe.ui.Dialog({
		title: `${tooth} - ${meta.names[tooth] || ""}`,
		fields: [
			{ fieldname: "condition", fieldtype: "Select", label: __("Tooth Condition"), options: Object.keys(meta.colors), default: current ? current.condition : "Caries" },
			{ fieldtype: "Section Break", label: __("Tooth Surfaces") },
			...["M", "O", "D", "B", "L"].map((letter, i) => [
				{ fieldname: `s_${letter}`, fieldtype: "Check", label: { M: __("Mesial"), O: __("Occlusal / Incisal"), D: __("Distal"), B: __("Buccal / Labial"), L: __("Lingual / Palatal") }[letter] },
				...(i < 4 ? [{ fieldtype: "Column Break" }] : []),
			]).flat(),
			{ fieldtype: "Section Break" },
			{ fieldname: "note", fieldtype: "Data", label: __("Note") },
			{ fieldname: "procedure", fieldtype: "Link", label: __("Plan a Procedure"), options: "Dental Procedure", get_query: () => ({ filters: { disabled: 0 } }),
				description: __("Optional: added to the patient's open treatment plan") },
		],
		primary_action_label: __("Save"),
		primary_action(values) {
			const surfaces = ["M", "O", "D", "B", "L"].filter((l) => values[`s_${l}`]).join("");
			const changed = !current || current.condition !== values.condition || (current.surfaces || "") !== surfaces || values.note;
			if (changed) {
				frm.add_child("conditions", { tooth, condition: values.condition, surfaces, note: values.note, date: frappe.datetime.get_today() });
			}
			const then = () => {
				d.hide();
				frm.reload_doc();
			};
			const plan = () =>
				values.procedure
					? frappe.call("shifa.specialty.dental.add_to_plan", { patient: frm.doc.patient, procedure: values.procedure, tooth, surfaces }).then(({ message }) => {
						frappe.show_alert({ message: __("Added to {0}", [message]), indicator: "green" });
						then();
					})
					: then();
			changed ? frm.save().then(plan) : plan();
		},
	});
	d.show();
};
