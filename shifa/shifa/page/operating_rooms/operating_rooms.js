// The operating room board: each theatre's operations of the day, with the team and where each
// stands. Refreshes itself, so it can stay open on a screen outside the theatres.
frappe.pages["operating-rooms"].on_page_load = function (wrapper) {
	frappe.ui.make_app_page({ parent: wrapper, title: __("Operating Rooms"), single_column: true });
	wrapper.board = new ShifaTheatreBoard(wrapper);
	$(wrapper).on("show", () => wrapper.board.refresh());
};

const SHIFA_STAGE_COLORS = {
	Booked: ["#e0e7ff", "#3730a3"],
	Planned: ["#f1f5f9", "#334155"],
	"In the Theatre": ["#fef3c7", "#92400e"],
	Finished: ["#dcfce7", "#166534"],
};

class ShifaTheatreBoard {
	constructor(wrapper) {
		this.page = wrapper.page;
		this.date = this.page.add_field({
			fieldname: "date",
			label: __("Date"),
			fieldtype: "Date",
			default: frappe.datetime.get_today(),
			change: () => this.refresh(),
		});
		this.page.set_secondary_action(__("Refresh"), () => this.refresh(), "refresh");
		// the printable list of the day's operations
		this.page.add_inner_button(__("Theatre List"), () =>
			frappe.set_route("query-report", "Theatre List", { date: this.date.get_value() })
		);
		if (frappe.model.can_create("Clinical Procedure")) {
			this.page.set_primary_action(__("New Operation"), () => frappe.new_doc("Clinical Procedure"), "add");
		}
		this.$body = $(`<div class="shifa-or"></div>`).appendTo(this.page.main);
		this.style();
		setInterval(() => {
			if (frappe.get_route()[0] === "operating-rooms" && !document.hidden) this.refresh();
		}, 30000);
	}

	refresh() {
		frappe.call("shifa.surgery.board.get_board", { date: this.date.get_value() }).then((r) => this.render(r.message));
	}

	render(board) {
		const esc = frappe.utils.escape_html;
		const counts = Object.entries(board.counts)
			.map(([stage, n]) => {
				const [bg, fg] = SHIFA_STAGE_COLORS[stage];
				return `<div class="or-count" style="background:${bg};color:${fg}"><b>${n}</b> ${__(stage)}</div>`;
			})
			.join("");
		const rooms = board.rooms.length
			? board.rooms
					.map((room) => {
						const ops = room.operations.length
							? room.operations
									.map((o) => {
										const [bg, fg] = SHIFA_STAGE_COLORS[o.stage];
										const team = [
											o.surgeon && `${__("Surgeon")}: ${esc(o.surgeon)}`,
											o.anaesthetist && `${__("Anaesthetist")}: ${esc(o.anaesthetist)}`,
											o.assistant && `${__("Assistant Surgeon")}: ${esc(o.assistant)}`,
										]
											.filter(Boolean)
											.join(" · ");
										const times = o.started ? `<span class="or-times">${o.started}${o.ended ? " → " + o.ended : ""}</span>` : "";
										return `
										<a class="or-op" style="border-inline-start-color:${fg}" href="/desk/${frappe.router.slug(o.doctype)}/${encodeURIComponent(o.name)}">
											<div class="or-time">${esc(o.time)}</div>
											<div class="or-main">
												<div class="or-operation">${esc(o.operation || __("Operation"))}</div>
												<div class="or-patient">${esc(o.patient || "")}</div>
												<div class="or-team">${team}</div>
											</div>
											<div class="or-side">
												<span class="or-stage" style="background:${bg};color:${fg}">${esc(o.stage_label)}</span>
												${times}
											</div>
										</a>`;
									})
									.join("")
							: `<div class="or-free">${__("No operations")}</div>`;
						return `
						<section class="or-room ${room.now ? "or-busy" : ""}">
							<header><span>${esc(room.label)}</span>${room.now ? `<span class="or-live">${__("In use")}</span>` : ""}</header>
							${ops}
						</section>`;
					})
					.join("")
			: `<div class="or-free">${__("No operating rooms yet. Add a service unit of the operating room type.")}</div>`;
		this.$body.html(`<div class="or-counts">${counts}</div><div class="or-rooms">${rooms}</div>`);
	}

	style() {
		if (document.getElementById("shifa-or-style")) return;
		$(`<style id="shifa-or-style">
			.shifa-or { padding: var(--padding-md) 0; }
			.shifa-or .or-counts { display: flex; gap: .5rem; flex-wrap: wrap; margin-bottom: 1rem; }
			.shifa-or .or-count { padding: .35rem .8rem; border-radius: 999px; font-size: .9rem; }
			.shifa-or .or-rooms { display: grid; grid-template-columns: repeat(auto-fill, minmax(340px, 1fr)); gap: 1rem; align-items: start; }
			.shifa-or .or-room { border: 1px solid var(--border-color); border-radius: var(--border-radius-lg); background: var(--card-bg); overflow: hidden; }
			.shifa-or .or-room.or-busy { border-color: #f59e0b; box-shadow: 0 0 0 1px #f59e0b; }
			.shifa-or .or-room header { display: flex; justify-content: space-between; align-items: center; padding: .7rem 1rem; font-weight: 700; font-size: 1.05rem; background: var(--bg-light-gray); }
			.shifa-or .or-live { font-size: .75rem; background: #f59e0b; color: #fff; border-radius: 999px; padding: .1rem .6rem; animation: or-pulse 1.6s infinite; }
			@keyframes or-pulse { 50% { opacity: .55; } }
			.shifa-or .or-op { display: flex; gap: .75rem; padding: .7rem 1rem; border-top: 1px solid var(--border-color); border-inline-start: 4px solid; color: inherit; text-decoration: none; }
			.shifa-or .or-op:hover { background: var(--bg-light-gray); }
			.shifa-or .or-time { font-weight: 700; font-variant-numeric: tabular-nums; direction: ltr; min-width: 3rem; }
			.shifa-or .or-main { flex: 1; min-width: 0; }
			.shifa-or .or-operation { font-weight: 600; }
			.shifa-or .or-patient { color: var(--text-color); }
			.shifa-or .or-team { color: var(--text-muted); font-size: .8rem; }
			.shifa-or .or-side { display: flex; flex-direction: column; align-items: flex-end; gap: .25rem; }
			.shifa-or .or-stage { font-size: .75rem; padding: .1rem .55rem; border-radius: 999px; white-space: nowrap; }
			.shifa-or .or-times { font-size: .75rem; color: var(--text-muted); direction: ltr; }
			.shifa-or .or-free { padding: 1rem; color: var(--text-muted); text-align: center; }
		</style>`).appendTo(document.head);
	}
}
