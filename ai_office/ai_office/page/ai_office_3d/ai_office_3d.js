// The AI Office: a live 3D view of the agents, with approvals and activity.

frappe.pages["ai-office-3d"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({ parent: wrapper, title: __("AI Office"), single_column: true });
	wrapper.ai_office = new AIOfficePage(page, wrapper);
};

frappe.pages["ai-office-3d"].on_page_show = function (wrapper) {
	wrapper.ai_office && wrapper.ai_office.refresh();
};

const esc = (s) => frappe.utils.escape_html(s == null ? "" : String(s));

class AIOfficePage {
	constructor(page, wrapper) {
		this.page = page;
		this.state = null;
		this.selected = null;
		this.page.set_secondary_action(__("Refresh"), () => this.refresh());
		this.page.add_inner_button(__("Approvals"), () =>
			frappe.set_route("List", "Agent Approval Request", { approver: frappe.session.user, status: "Pending" })
		);
		this.page.add_inner_button(__("AI Agents"), () => frappe.set_route("List", "AI Agent"));

		this.$body = $(`
			<div class="aio-layout">
				<div class="aio-stage"><div class="aio-loading text-muted">${__("Loading office…")}</div></div>
				<div class="aio-panel">
					<div class="aio-card aio-agent"></div>
					<div class="aio-card"><div class="aio-card-title">${__("Waiting for you")}</div><div class="aio-approvals"></div></div>
					<div class="aio-card"><div class="aio-card-title">${__("Activity")}</div><div class="aio-feed"></div></div>
				</div>
			</div>`).appendTo(this.page.main);
		this.$stage = this.$body.find(".aio-stage");

		frappe.require("ai_office_3d.bundle.js", () => {
			this.$stage.empty();
			this.scene = new ai_office.OfficeScene(this.$stage[0], { onSelect: (name) => this.select(name) });
			this.refresh();
		});

		this._debounced = frappe.utils.debounce(() => this.refresh(), 700);
		frappe.realtime.on("ai_office_agent_update", () => this._debounced());
		setInterval(() => {
			if (frappe.get_route_str() === "ai-office-3d") this.refresh();
		}, 60 * 1000);
		$(window).on("resize", () => this.scene && this.scene.resize());
	}

	refresh() {
		return frappe.xcall("ai_office.api.office_state").then((state) => {
			this.state = state;
			this.scene && this.scene.update(state);
			this.render_agent();
			this.render_approvals();
			this.render_feed();
		});
	}

	select(name) {
		this.selected = name;
		this.render_agent();
	}

	render_agent() {
		const $c = this.$body.find(".aio-agent");
		const a = this.state && this.state.agents.find((x) => x.name === this.selected);
		if (!a) {
			const n = this.state ? this.state.agents.length : 0;
			$c.html(`<div class="aio-card-title">${__("Agents")}</div>
				<div class="text-muted">${
					n
						? __("{0} agent(s). Click a character to see what they are doing.", [n])
						: __("No agents you can see yet.")
				}</div>`);
			return;
		}
		const where = {
			desk: __("At their desk"),
			meeting: __("In the meeting room"),
			library: __("In the library"),
			break_room: __("In the break room"),
			bed: __("Asleep"),
		}[a.place];
		const today = Object.entries(a.today || {})
			.map(([s, n]) => `<span class="indicator-pill ${this.color(s)}">${esc(__(s))}: ${n}</span>`)
			.join(" ");
		const task = a.current_task
			? `<a href="/app/agent-task/${encodeURIComponent(a.current_task.name)}">${esc(a.current_task.title)}</a>
			   <span class="text-muted">(${esc(__(a.current_task.status))})</span>`
			: `<span class="text-muted">${__("Nothing right now")}</span>`;
		const who =
			a.agent_type === "Twin"
				? __("Twin of {0}", [esc(a.twin_of)])
				: (a.roles || []).length
				? __("Roles: {0}", [(a.roles || []).map(esc).join(", ")])
				: __("Independent agent");

		$c.html(`
			<div class="aio-card-title" style="display:flex;align-items:center;gap:8px">
				<span class="aio-dot" style="background:${esc(a.color)}"></span>${esc(a.agent_name)}
			</div>
			<div class="text-muted">${esc(a.job_title || a.role_kind)} · ${esc(__(a.status))}</div>
			<div style="margin-top:8px">${esc(where)}</div>
			<div style="margin-top:4px">${who}</div>
			<div style="margin-top:8px"><b>${__("Current task")}:</b> ${task}</div>
			<div style="margin-top:8px">${today || `<span class="text-muted">${__("No tasks today")}</span>`}</div>
			<div style="margin-top:10px;display:flex;gap:6px">
				${a.can_chat ? `<button class="btn btn-xs btn-primary aio-chat">${__("Chat")}</button>` : ""}
				<button class="btn btn-xs btn-default aio-open">${__("Open")}</button>
				<button class="btn btn-xs btn-default aio-tasks">${__("Tasks")}</button>
			</div>`);
		$c.find(".aio-chat").on("click", () => ai_office.open_chat(a.name, a.agent_name));
		$c.find(".aio-open").on("click", () => frappe.set_route("Form", "AI Agent", a.name));
		$c.find(".aio-tasks").on("click", () => frappe.set_route("List", "Agent Task", { agent: a.name }));
	}

	render_approvals() {
		const $c = this.$body.find(".aio-approvals");
		const rows = (this.state && this.state.approvals) || [];
		if (!rows.length) {
			$c.html(`<div class="text-muted">${__("Nothing to approve.")}</div>`);
			return;
		}
		$c.html(
			rows
				.map(
					(r) => `
				<div class="aio-approval" data-name="${esc(r.name)}">
					<div><b>${esc(r.agent)}</b> · ${esc(r.requested_action)}</div>
					<div>${esc(r.summary)}</div>
					<div class="text-muted small">${esc(r.reference_doctype || "")} ${esc(r.reference_name || "")}
						· ${frappe.datetime.comment_when(r.creation)}</div>
					<div style="margin-top:6px;display:flex;gap:6px">
						<button class="btn btn-xs btn-primary" data-act="Approved">${__("Approve")}</button>
						<button class="btn btn-xs btn-default" data-act="Rejected">${__("Reject")}</button>
						<button class="btn btn-xs btn-link" data-act="review">${__("Review")}</button>
					</div>
				</div>`
				)
				.join("")
		);
		$c.find("button").on("click", (e) => {
			const $b = $(e.currentTarget);
			const name = $b.closest(".aio-approval").attr("data-name");
			const act = $b.attr("data-act");
			if (act === "review") return frappe.set_route("Form", "Agent Approval Request", name);
			if (act === "Approved") {
				frappe.confirm(__("This will run now, as you, with your own permissions. Continue?"), () =>
					ai_office.decide_approval(name, "Approved").then(() => this.refresh())
				);
			} else {
				frappe.prompt(
					{ fieldname: "comment", fieldtype: "Small Text", label: __("Why? (optional)") },
					(v) => ai_office.decide_approval(name, "Rejected", v.comment).then(() => this.refresh()),
					__("Reject request"),
					__("Reject")
				);
			}
		});
	}

	render_feed() {
		const $c = this.$body.find(".aio-feed");
		const rows = (this.state && this.state.feed) || [];
		$c.html(
			rows.length
				? rows
						.map(
							(t) => `<div class="aio-feed-row">
						<span class="indicator-pill ${this.color(t.status)}">${esc(__(t.status))}</span>
						<a href="/app/agent-task/${encodeURIComponent(t.name)}"><b>${esc(t.agent)}</b> · ${esc(t.title)}</a>
						<div class="text-muted small">${frappe.datetime.comment_when(t.modified)}</div>
					</div>`
						)
						.join("")
				: `<div class="text-muted">${__("No recent activity.")}</div>`
		);
	}

	color(status) {
		return (
			{
				Queued: "gray",
				Running: "blue",
				"Waiting Approval": "orange",
				Done: "green",
				Failed: "red",
				Cancelled: "gray",
			}[status] || "gray"
		);
	}
}
