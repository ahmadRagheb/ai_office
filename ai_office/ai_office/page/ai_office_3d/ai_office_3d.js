// The AI Office: a live 3D office of the agents, with profiles, chat, meetings, approvals and an office designer.

frappe.pages["ai-office-3d"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({ parent: wrapper, title: __("AI Office"), single_column: true });
	wrapper.ai_office = new AIOfficePage(page, wrapper);
};

frappe.pages["ai-office-3d"].on_page_show = function (wrapper) {
	wrapper.ai_office && wrapper.ai_office.refresh();
};

const esc = (s) => frappe.utils.escape_html(s == null ? "" : String(s));

const STATUS_COLOR = {
	Queued: "gray",
	Running: "blue",
	"Waiting Approval": "orange",
	Done: "green",
	Failed: "red",
	Cancelled: "gray",
};

const PLACE_TEXT = {
	desk: __("At their desk"),
	meeting: __("In the meeting room"),
	library: __("In the library"),
	break_room: __("In the lounge"),
	bed: __("Asleep"),
};

class AIOfficePage {
	constructor(page, wrapper) {
		this.page = page;
		this.state = null;
		this.selected = null;
		this.tab = "job";
		this.profile = null;
		this.designing = false;
		this.layoutKey = null;

		this.page.set_secondary_action(__("Refresh"), () => this.refresh());
		this.page.add_inner_button(__("Approvals"), () =>
			frappe.set_route("List", "Agent Approval Request", { approver: frappe.session.user, status: "Pending" })
		);
		this.page.add_inner_button(__("AI Agents"), () => frappe.set_route("List", "AI Agent"));

		this.$body = $(`
			<div class="aio-layout">
				<div class="aio-stage">
					<div class="aio-loading text-muted">${__("Loading office…")}</div>
					<div class="aio-toolbar">
						<button class="btn btn-xs btn-default aio-view" title="${__("Switch view (T)")}"></button>
						<button class="btn btn-xs btn-default aio-zoom-in" title="${__("Zoom in")}">+</button>
						<button class="btn btn-xs btn-default aio-zoom-out" title="${__("Zoom out")}">−</button>
					</div>
					<div class="aio-design-banner">${__("Design mode — drag furniture or rooms to move them · R rotates · Delete removes")}</div>
				</div>
				<div class="aio-panel"></div>
			</div>`).appendTo(this.page.main);
		this.$stage = this.$body.find(".aio-stage");
		this.$panel = this.$body.find(".aio-panel");

		frappe.require("ai_office_3d.bundle.js", () => {
			this.$stage.find(".aio-loading").remove();
			const holder = $(`<div class="aio-canvas"></div>`).prependTo(this.$stage)[0];
			this.scene = new ai_office.OfficeScene(holder, {
				onSelect: (name) => this.select(name),
				onDesignSelect: () => this.designing && this.render_design(),
			});
			this.scene.onViewChange = () => this.render_view_button();
			this.render_view_button();
			this.refresh();
		});

		this.$stage.find(".aio-view").on("click", () => {
			this.scene && this.scene.toggleView();
			this.render_view_button();
		});
		this.$stage.find(".aio-zoom-in").on("click", () => this.scene && this.scene.zoom(0.8));
		this.$stage.find(".aio-zoom-out").on("click", () => this.scene && this.scene.zoom(1.25));

		this._debounced = frappe.utils.debounce(() => this.refresh(), 700);
		frappe.realtime.on("ai_office_agent_update", () => this._debounced());
		frappe.realtime.on("ai_office_chat", (data) => {
			if (data && data.agent === this.selected && this.tab === "chat") this.load_chat(true);
		});
		setInterval(() => {
			if (frappe.get_route_str() === "ai-office-3d" && !this.designing) this.refresh();
		}, 60 * 1000);
		$(window).on("resize", () => this.scene && this.scene.resize());
	}

	render_view_button() {
		const top = this.scene && this.scene.view === "top";
		this.$stage.find(".aio-view").text(top ? __("Angled view") : __("Top view"));
	}

	setup_manager_buttons() {
		if (this._manager_buttons || !this.state || !this.state.is_system_manager) return;
		this._manager_buttons = true;
		this.page.add_inner_button(__("Meeting"), () => this.call_meeting());
		this.page.add_inner_button(__("Design office"), () => this.toggle_design(true));
	}

	refresh() {
		return frappe.xcall("ai_office.api.office_state").then((state) => {
			this.state = state;
			this.setup_manager_buttons();
			if (!this.scene) return;
			const key = JSON.stringify(state.layout || null);
			if (!this.designing && key !== this.layoutKey) {
				this.layoutKey = key;
				this.scene.setLayout(state.layout);
			}
			this.scene.update(state);
			if (this.designing) return;
			// Keep an open chat as it is (the user may be typing); refresh everything else.
			const chatting = this.selected && this.tab === "chat" && this.$chat;
			if (chatting) this.render_side();
			else {
				this.render_panel();
				if (this.selected) this.load_profile();
			}
		});
	}

	select(name) {
		if (this.designing) return;
		if (name !== this.selected) {
			this.selected = name;
			this.profile = null;
			if (name) this.load_profile();
		}
		this.render_panel();
	}

	load_profile() {
		const name = this.selected;
		return frappe.xcall("ai_office.api.agent_profile", { agent: name }).then((p) => {
			if (this.selected !== name) return;
			this.profile = p;
			this.render_panel();
		});
	}

	// ------------------------------------------------------------- panel

	render_panel() {
		this.$chat = null;
		this.$panel.empty();
		const a = this.state && this.state.agents.find((x) => x.name === this.selected);
		if (a) this.$panel.append(this.render_profile(a));
		else this.$panel.append(this.render_team());
		this.$panel.append(
			`<div class="aio-card"><div class="aio-card-title">${__("Waiting for you")}</div><div class="aio-approvals"></div></div>`
		);
		this.$panel.append(`<div class="aio-card"><div class="aio-card-title">${__("Activity")}</div><div class="aio-feed"></div></div>`);
		this.render_side();
	}

	render_side() {
		this.render_approvals();
		this.render_feed();
	}

	render_team() {
		const agents = (this.state && this.state.agents) || [];
		const $c = $(`<div class="aio-card">
			<div class="aio-card-title">${__("Your team")}</div>
			<div class="text-muted small" style="margin-bottom:6px">${
				agents.length ? __("Click a person in the office, or a name below.") : __("No agents you can see yet.")
			}</div>
			<div class="aio-team"></div></div>`);
		const $t = $c.find(".aio-team");
		for (const a of agents) {
			const task = a.current_task ? esc(a.current_task.title) : `<span class="text-muted">${esc(PLACE_TEXT[a.place] || "")}</span>`;
			$(`<div class="aio-team-row">
					<span class="aio-dot" style="background:${esc(a.color)}"></span>
					<div style="min-width:0">
						<div><b>${esc(a.agent_name)}</b> <span class="text-muted small">${esc(a.job_title || a.role_kind)}</span></div>
						<div class="small aio-ellipsis">${task}</div>
					</div>
				</div>`)
				.on("click", () => this.scene && this.scene.select(a.name))
				.appendTo($t);
		}
		return $c;
	}

	render_profile(a) {
		const p = this.profile && this.profile.name === a.name ? this.profile : null;
		const who =
			a.agent_type === "Twin"
				? __("Twin of {0}", [esc(a.twin_of)])
				: (a.roles || []).length
				? __("Roles: {0}", [(a.roles || []).map(esc).join(", ")])
				: __("Independent agent");
		const today = Object.entries(a.today || {})
			.map(([s, n]) => `<span class="indicator-pill ${STATUS_COLOR[s] || "gray"}">${esc(__(s))}: ${n}</span>`)
			.join(" ");
		const task = a.current_task
			? `<a href="/app/agent-task/${encodeURIComponent(a.current_task.name)}">${esc(a.current_task.title)}</a>
			   <span class="text-muted">(${esc(__(a.current_task.status))})</span>`
			: `<span class="text-muted">${__("Nothing right now")}</span>`;

		const $c = $(`<div class="aio-card aio-profile">
			<div class="aio-profile-head">
				<span class="aio-avatar" style="background:${esc(a.color)}">${esc((a.agent_name || "?").replace(/^Demo /, "").charAt(0))}</span>
				<div style="flex:1;min-width:0">
					<div class="aio-card-title" style="margin:0">${esc(a.agent_name)}</div>
					<div class="text-muted small">${esc(a.job_title || a.role_kind)} · ${esc(__(a.status))}${
						a.department ? " · " + esc(a.department) : ""
					}</div>
				</div>
				<button class="btn btn-xs btn-default aio-close" title="${__("Close")}">✕</button>
			</div>
			<div class="small" style="margin-top:6px">${esc(PLACE_TEXT[a.place] || "")} · ${who}</div>
			<div class="small" style="margin-top:4px"><b>${__("Now")}:</b> ${task}</div>
			<div style="margin-top:6px">${today || `<span class="text-muted small">${__("No tasks today")}</span>`}</div>
			<div class="aio-tabs">
				<button data-tab="job">${__("Job description")}</button>
				<button data-tab="tasks">${__("Tasks")}</button>
				<button data-tab="chat">${__("Chat")}</button>
			</div>
			<div class="aio-tab-body"></div>
		</div>`);
		$c.find(".aio-close").on("click", () => this.scene.select(null));
		$c.find(".aio-tabs button").each((_, b) => $(b).toggleClass("active", $(b).attr("data-tab") === this.tab));
		$c.find(".aio-tabs button").on("click", (e) => {
			this.tab = $(e.currentTarget).attr("data-tab");
			this.render_panel();
		});
		const $body = $c.find(".aio-tab-body");
		if (!p) $body.html(`<div class="text-muted small">${__("Loading…")}</div>`);
		else if (this.tab === "tasks") this.render_tasks_tab($body, p);
		else if (this.tab === "chat") this.render_chat_tab($body, p);
		else this.render_job_tab($body, p);
		return $c;
	}

	render_job_tab($b, p) {
		const row = (k, v) => (v ? `<tr><td class="text-muted">${k}</td><td>${v}</td></tr>` : "");
		const list = (items) => items.map((x) => `<li>${x}</li>`).join("");
		$b.html(`
			<table class="aio-kv">
				${row(__("Type"), esc(__(p.agent_type)))}
				${row(__("Twin of"), esc(p.twin_of))}
				${row(__("Manager"), esc(p.manager))}
				${row(__("Department"), esc(p.department))}
				${row(__("Policy"), esc(p.policy))}
			</table>
			<div class="aio-sub">${__("Instructions")}</div>
			<div class="aio-instructions">${esc(p.instructions || __("No instructions written yet."))}</div>
			${p.skills.length ? `<div class="aio-sub">${__("Skills")}</div><ul class="aio-list">${list(p.skills.map(esc))}</ul>` : ""}
			${
				p.schedule.length
					? `<div class="aio-sub">${__("Schedule")}</div><ul class="aio-list">${list(
							p.schedule.map((s) => `${esc(s.title)} <code>${esc(s.cron)}</code>`)
					  )}</ul>`
					: ""
			}
			${
				p.triggers.length
					? `<div class="aio-sub">${__("Event triggers")}</div><ul class="aio-list">${list(
							p.triggers.map((t) => `${esc(t.doctype)} · ${esc(t.event)}`)
					  )}</ul>`
					: ""
			}
			<div class="aio-actions">
				<button class="btn btn-xs btn-default aio-open">${__("Open agent")}</button>
			</div>`);
		$b.find(".aio-open").on("click", () => frappe.set_route("Form", "AI Agent", p.name));
	}

	render_tasks_tab($b, p) {
		const rows = p.tasks
			.map(
				(t) => `<div class="aio-feed-row">
					<span class="indicator-pill ${STATUS_COLOR[t.status] || "gray"}">${esc(__(t.status))}</span>
					<a href="/app/agent-task/${encodeURIComponent(t.name)}">${esc(t.title)}</a>
					<div class="text-muted small">${esc(__(t.source))} · ${frappe.datetime.comment_when(t.creation)}</div>
					${t.result_summary ? `<div class="small aio-ellipsis-2">${esc(t.result_summary)}</div>` : ""}
				</div>`
			)
			.join("");
		$b.html(`
			<div class="aio-actions" style="margin:0 0 6px">
				${p.can_assign ? `<button class="btn btn-xs btn-primary aio-give">${__("Give a task")}</button>` : ""}
				<button class="btn btn-xs btn-default aio-all">${__("All tasks")}</button>
			</div>
			${rows || `<div class="text-muted small">${__("No tasks yet.")}</div>`}`);
		$b.find(".aio-all").on("click", () => frappe.set_route("List", "Agent Task", { agent: p.name }));
		$b.find(".aio-give").on("click", () =>
			frappe.prompt(
				{ fieldname: "prompt", fieldtype: "Small Text", label: __("What should {0} do?", [p.agent_name]), reqd: 1 },
				(v) =>
					frappe.xcall("ai_office.api.run_now", { agent: p.name, prompt: v.prompt }).then(() => {
						frappe.show_alert({ message: __("Task given to {0}", [p.agent_name]), indicator: "green" });
						this.load_profile();
					}),
				__("Give {0} a task", [p.agent_name]),
				__("Start")
			)
		);
	}

	// -------------------------------------------------------------- chat

	render_chat_tab($b, p) {
		if (!p.can_chat) {
			$b.html(
				`<div class="text-muted small">${__(
					"You can chat with an agent that is your Twin or that you manage, when its Desk Chat channel is on."
				)}</div>`
			);
			return;
		}
		const Rec = window.SpeechRecognition || window.webkitSpeechRecognition;
		const speak = localStorage.getItem("ai_office_speak") === "1";
		$b.html(`
			<div class="aio-chat-log"><div class="text-muted small">${__("Loading…")}</div></div>
			<textarea class="form-control aio-chat-input" rows="2" placeholder="${__("Write to {0}…", [esc(p.agent_name)])}"></textarea>
			<div class="aio-actions" style="justify-content:space-between">
				<label class="small" style="margin:0;display:flex;gap:4px;align-items:center">
					<input type="checkbox" class="aio-speak" ${speak ? "checked" : ""}> ${__("Read replies aloud")}
				</label>
				<div style="display:flex;gap:6px">
					${Rec ? `<button class="btn btn-xs btn-default aio-mic" title="${__("Speak")}">🎤</button>` : ""}
					<button class="btn btn-xs btn-primary aio-send">${__("Send")}</button>
				</div>
			</div>`);
		this.$chat = $b;
		this.load_chat(false);

		const $in = $b.find(".aio-chat-input");
		const send = () => {
			const text = ($in.val() || "").trim();
			if (!text) return;
			$b.find(".aio-send").prop("disabled", true);
			frappe
				.xcall("ai_office.api.send_message", { agent: p.name, text })
				.then(() => {
					$in.val("");
					this.load_chat(false);
				})
				.finally(() => $b.find(".aio-send").prop("disabled", false));
		};
		$b.find(".aio-send").on("click", send);
		$in.on("keydown", (e) => {
			if (e.key === "Enter" && !e.shiftKey) {
				e.preventDefault();
				send();
			}
		});
		$b.find(".aio-speak").on("change", (e) => localStorage.setItem("ai_office_speak", e.target.checked ? "1" : "0"));
		$b.find(".aio-mic").on("click", (e) => this.listen($(e.currentTarget), $in));
	}

	load_chat(from_realtime) {
		const p = this.profile;
		if (!p || !this.$chat) return;
		frappe.xcall("ai_office.api.get_chat", { agent: p.name }).then((rows) => {
			if (!this.$chat || this.profile !== p) return;
			const $log = this.$chat.find(".aio-chat-log");
			$log.html(
				rows.length
					? rows
							.map((m) => {
								const mine = m.direction === "in";
								return `<div class="aio-msg ${mine ? "mine" : ""}">
									<div class="aio-msg-bubble">${esc(m.content).replace(/\n/g, "<br>")}
										<div class="text-muted small">${frappe.datetime.comment_when(m.creation)}</div>
									</div></div>`;
							})
							.join("")
					: `<div class="text-muted small" style="text-align:center;padding:16px">${__("No messages yet. Say hello!")}</div>`
			);
			$log.scrollTop($log[0].scrollHeight);
			const last = rows.filter((m) => m.direction === "out").pop();
			if (last && from_realtime && last.name !== this._lastSpoken && localStorage.getItem("ai_office_speak") === "1") {
				this.say(last.content, p.name);
			}
			if (last) this._lastSpoken = last.name;
		});
	}

	listen($btn, $in) {
		const Rec = window.SpeechRecognition || window.webkitSpeechRecognition;
		if (!Rec) return;
		if (this._rec) {
			this._rec.stop();
			return;
		}
		const rec = new Rec();
		rec.lang = (frappe.boot.lang || "en").startsWith("ar") ? "ar-SA" : navigator.language || "en-US";
		rec.interimResults = true;
		const base = $in.val() ? $in.val() + " " : "";
		rec.onresult = (e) => {
			const text = Array.from(e.results)
				.map((r) => r[0].transcript)
				.join("");
			$in.val(base + text);
		};
		rec.onend = () => {
			this._rec = null;
			$btn.removeClass("btn-danger").text("🎤");
		};
		rec.onerror = () => rec.stop();
		this._rec = rec;
		$btn.addClass("btn-danger").text("■");
		rec.start();
	}

	say(text, agent) {
		if (!window.speechSynthesis) return;
		const u = new SpeechSynthesisUtterance(text);
		const arabic = /[؀-ۿ]/.test(text);
		u.lang = arabic ? "ar-SA" : "en-US";
		const voices = speechSynthesis.getVoices().filter((v) => v.lang.startsWith(arabic ? "ar" : "en"));
		if (voices.length) {
			let h = 0;
			for (const ch of agent) h = (h * 31 + ch.charCodeAt(0)) >>> 0;
			u.voice = voices[h % voices.length]; // each agent keeps its own voice
		}
		speechSynthesis.cancel();
		speechSynthesis.speak(u);
	}

	// ----------------------------------------------------------- meeting

	call_meeting() {
		const agents = ((this.state && this.state.agents) || []).filter((a) => a.status === "Active");
		if (!agents.length) {
			frappe.msgprint(__("No active agents to invite."));
			return;
		}
		const d = new frappe.ui.Dialog({
			title: __("Call a meeting"),
			fields: [
				{ fieldname: "topic", fieldtype: "Small Text", label: __("Topic"), reqd: 1 },
				{
					fieldname: "agents",
					fieldtype: "MultiCheck",
					label: __("Who attends"),
					reqd: 1,
					columns: 2,
					options: agents.map((a) => ({ label: a.agent_name, value: a.name, checked: a.name === this.selected })),
				},
				{
					fieldtype: "HTML",
					options: `<div class="text-muted small">${__(
						"Each attendee gets a meeting task on this topic and walks to the meeting room while working on it. Their input appears under Tasks."
					)}</div>`,
				},
			],
			primary_action_label: __("Start meeting"),
			primary_action: (v) => {
				if (!v.agents || !v.agents.length) {
					frappe.msgprint(__("Choose at least one attendee."));
					return;
				}
				frappe.xcall("ai_office.api.start_meeting", { topic: v.topic, agents: v.agents }).then((r) => {
					d.hide();
					frappe.show_alert({ message: __("Meeting started with {0} attendee(s)", [r.tasks.length]), indicator: "green" });
					this.refresh();
				});
			},
		});
		d.show();
	}

	// ------------------------------------------------------------ design

	toggle_design(on) {
		if (!this.scene) return;
		this.designing = on;
		this.$body.toggleClass("aio-design-on", on);
		this.selected = null;
		this.profile = null;
		this.scene.select(null, false);
		this.scene.setDesignMode(on);
		if (on) this.render_design();
		else this.render_panel();
	}

	render_design() {
		const types = ai_office.office.FURNITURE_TYPES;
		const kinds = ai_office.office.ROOM_KINDS;
		const layout = this.scene.layout;
		const sel = this.scene.selectedItem();
		let selHtml = `<div class="text-muted small">${__("Click a piece of furniture or a room to select it.")}</div>`;
		if (sel && sel.item) {
			if (sel.kind === "furniture") {
				const t = types.find((x) => x.type === sel.item.type);
				selHtml = `<div><b>${esc(__(t ? t.label : sel.item.type))}</b></div>
					<div class="aio-actions">
						<button class="btn btn-xs btn-default" data-act="rotate">${__("Rotate")}</button>
						<button class="btn btn-xs btn-default" data-act="remove">${__("Remove")}</button>
					</div>`;
			} else {
				const r = sel.item;
				selHtml = `<div><b>${esc(r.label || __(kinds[r.kind]))}</b>
						<span class="text-muted small">${esc(__(kinds[r.kind]))}${r.department ? " · " + esc(r.department) : ""}</span></div>
					<div class="aio-actions">
						<button class="btn btn-xs btn-default" data-act="edit-room">${__("Edit room")}</button>
						<button class="btn btn-xs btn-default" data-act="remove">${__("Remove")}</button>
					</div>`;
			}
		}
		this.$panel.html(`
			<div class="aio-card">
				<div class="aio-card-title">${__("Design office")}</div>
				<div class="text-muted small">${__(
					"Drag furniture or rooms to move them. R rotates, Delete removes, T switches view. Changes are kept only when you save."
				)}</div>
			</div>
			<div class="aio-card"><div class="aio-card-title">${__("Selected")}</div>${selHtml}</div>
			<div class="aio-card">
				<div class="aio-card-title">${__("Add furniture")}</div>
				<div class="aio-palette">${types
					.map((t) => `<button class="btn btn-xs btn-default" data-type="${esc(t.type)}">${esc(__(t.label))}</button>`)
					.join("")}</div>
			</div>
			<div class="aio-card">
				<div class="aio-card-title">${__("Rooms and departments")}</div>
				<div class="aio-actions" style="margin-top:0">
					<button class="btn btn-xs btn-default" data-act="add-dept">${__("Add department")}</button>
					<button class="btn btn-xs btn-default" data-act="add-room">${__("Add room")}</button>
				</div>
				<div class="text-muted small" style="margin-top:6px">${__(
					"After pressing, drag an area on the floor. Agents of a department sit in its area; everyone else sits in the open office."
				)}</div>
			</div>
			<div class="aio-card">
				<div class="aio-card-title">${__("Look")}</div>
				<div class="aio-look">
					<label>${__("Floor")} <input type="color" class="aio-floor" value="${esc(layout.floor_color)}"></label>
					<label>${__("Walls")} <input type="color" class="aio-wall" value="${esc(layout.wall_color)}"></label>
					<label>${__("Lighting")}
						<select class="form-control input-xs aio-light">
							<option value="auto">${__("Auto (office hours)")}</option>
							<option value="day">${__("Day")}</option>
							<option value="night">${__("Night")}</option>
						</select>
					</label>
				</div>
			</div>
			<div class="aio-card aio-design-footer">
				<button class="btn btn-sm btn-primary" data-act="save">${__("Save design")}</button>
				<button class="btn btn-sm btn-default" data-act="cancel">${__("Cancel")}</button>
				<button class="btn btn-sm btn-link" data-act="reset">${__("Reset to default")}</button>
			</div>`);

		const $p = this.$panel;
		$p.find(".aio-light").val(layout.lighting || "auto");
		$p.find(".aio-palette button").on("click", (e) => this.scene.addFurniture($(e.currentTarget).attr("data-type")));
		$p.find(".aio-floor").on("change", (e) => this.scene.setColors({ floor_color: e.target.value }));
		$p.find(".aio-wall").on("change", (e) => this.scene.setColors({ wall_color: e.target.value }));
		$p.find(".aio-light").on("change", (e) => this.scene.setLighting(e.target.value));
		$p.find("[data-act]").on("click", (e) => {
			const act = $(e.currentTarget).attr("data-act");
			if (act === "rotate") this.scene.rotateSelected();
			if (act === "remove") this.scene.removeSelected();
			if (act === "edit-room") this.edit_room(sel.item);
			if (act === "add-dept") this.draw_room("department");
			if (act === "add-room") this.draw_room("meeting");
			if (act === "save") this.save_design();
			if (act === "cancel") this.cancel_design();
			if (act === "reset") this.reset_design();
		});
	}

	draw_room(kind) {
		frappe.show_alert({ message: __("Drag an area on the floor"), indicator: "blue" });
		this.scene.startDrawRoom((rect) => {
			const room = {
				kind,
				label: kind === "department" ? "" : __("New room"),
				color: kind === "department" ? "#e3ecf7" : "#e8e1f0",
				walls: kind !== "department",
				door: "bottom",
				...rect,
			};
			this.edit_room(room, true);
		});
	}

	edit_room(room, is_new = false) {
		const kinds = ai_office.office.ROOM_KINDS;
		const d = new frappe.ui.Dialog({
			title: is_new ? __("New room") : __("Edit room"),
			fields: [
				{
					fieldname: "kind",
					fieldtype: "Select",
					label: __("Kind"),
					options: Object.entries(kinds).map(([value, label]) => ({ value, label: __(label) })),
					default: room.kind,
					reqd: 1,
				},
				{ fieldname: "label", fieldtype: "Data", label: __("Name on the floor"), default: room.label },
				{
					fieldname: "department",
					fieldtype: "Link",
					options: "Department",
					label: __("Department"),
					default: room.department,
					depends_on: "eval:doc.kind=='department'",
					description: __("Agents of this department get their desks here."),
				},
				{ fieldname: "color", fieldtype: "Color", label: __("Floor colour"), default: room.color },
				{ fieldtype: "Column Break" },
				{ fieldname: "walls", fieldtype: "Check", label: __("Separate room with glass walls"), default: room.walls ? 1 : 0 },
				{
					fieldname: "door",
					fieldtype: "Select",
					label: __("Door side"),
					options: [
						{ value: "bottom", label: __("Front") },
						{ value: "top", label: __("Back") },
						{ value: "left", label: __("Left") },
						{ value: "right", label: __("Right") },
					],
					default: room.door || "bottom",
					depends_on: "walls",
				},
				{ fieldname: "w", fieldtype: "Float", label: __("Width"), default: room.w },
				{ fieldname: "d", fieldtype: "Float", label: __("Depth"), default: room.d },
			],
			primary_action_label: is_new ? __("Add") : __("Apply"),
			primary_action: (v) => {
				const patch = {
					kind: v.kind,
					label: v.label || "",
					department: v.kind === "department" ? v.department || null : null,
					color: v.color || room.color,
					walls: !!v.walls,
					door: v.door || "bottom",
					w: Math.max(3, Math.min(60, flt(v.w) || room.w)),
					d: Math.max(3, Math.min(60, flt(v.d) || room.d)),
				};
				if (patch.kind === "department" && !patch.label && patch.department) patch.label = patch.department;
				if (is_new) this.scene.addRoom({ ...room, ...patch });
				else this.scene.updateRoom(room.id, patch);
				d.hide();
				this.render_design();
			},
		});
		d.show();
	}

	save_design() {
		frappe.xcall("ai_office.api.save_office_layout", { layout: JSON.stringify(this.scene.getLayout()) }).then((clean) => {
			this.layoutKey = JSON.stringify(clean);
			this.scene.setLayout(clean);
			frappe.show_alert({ message: __("Office design saved"), indicator: "green" });
			this.toggle_design(false);
			this.refresh();
		});
	}

	cancel_design() {
		this.layoutKey = null; // forces the saved layout to be drawn again
		this.toggle_design(false);
		this.refresh();
	}

	reset_design() {
		frappe.confirm(__("Go back to the default office layout? Your saved design will be replaced."), () =>
			frappe.xcall("ai_office.api.reset_office_layout").then(() => {
				this.layoutKey = null;
				this.toggle_design(false);
				this.refresh();
			})
		);
	}

	// ----------------------------------------------------- approvals, feed

	render_approvals() {
		const $c = this.$panel.find(".aio-approvals");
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
		const $c = this.$panel.find(".aio-feed");
		const rows = (this.state && this.state.feed) || [];
		$c.html(
			rows.length
				? rows
						.map(
							(t) => `<div class="aio-feed-row">
						<span class="indicator-pill ${STATUS_COLOR[t.status] || "gray"}">${esc(__(t.status))}</span>
						<a href="/app/agent-task/${encodeURIComponent(t.name)}"><b>${esc(t.agent)}</b> · ${esc(t.title)}</a>
						<div class="text-muted small">${frappe.datetime.comment_when(t.modified)}</div>
					</div>`
						)
						.join("")
				: `<div class="text-muted">${__("No recent activity.")}</div>`
		);
	}
}
