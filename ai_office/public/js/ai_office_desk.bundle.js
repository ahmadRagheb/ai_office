// AI Office helpers available everywhere in the desk (chat dialog, approval helpers).

frappe.provide("ai_office");

ai_office.decide_approval = function (name, decision, comment) {
	return frappe.call({
		method: "ai_office.api.decide_approval",
		args: { name, decision, comment },
		freeze: true,
		freeze_message: decision === "Approved" ? __("Running as you…") : __("Rejecting…"),
	});
};

ai_office.payload_preview = function (payload) {
	let p = {};
	try {
		p = typeof payload === "string" ? JSON.parse(payload || "{}") : payload || {};
	} catch (e) {
		return `<pre>${frappe.utils.escape_html(String(payload))}</pre>`;
	}
	const esc = (v) => frappe.utils.escape_html(typeof v === "string" ? v : JSON.stringify(v, null, 2));
	const rows = [];
	if (p.action) rows.push([__("Action"), `<b>${esc(p.action)}</b>`]);
	if (p.doctype)
		rows.push([
			__("Document"),
			p.name
				? `<a href="${frappe.utils.escape_html(
						"/app/" + encodeURIComponent(frappe.router.slug(p.doctype)) + "/" + encodeURIComponent(p.name)
				  )}">${esc(p.doctype)} ${esc(p.name)}</a>`
				: esc(p.doctype),
		]);
	if (p.email) {
		rows.push([__("To"), esc(p.email.recipients || "")]);
		if (p.email.cc) rows.push([__("CC"), esc(p.email.cc)]);
		rows.push([__("Subject"), esc(p.email.subject || "")]);
		rows.push([__("Message"), `<div style="white-space:pre-wrap">${esc(p.email.message || "")}</div>`]);
	}
	if (p.values) rows.push([__("Values"), `<pre style="margin:0">${esc(p.values)}</pre>`]);
	const table = rows
		.map(([k, v]) => `<tr><td class="text-muted" style="width:120px;vertical-align:top">${k}</td><td>${v}</td></tr>`)
		.join("");
	return `<table class="table table-sm" style="margin:0">${table}</table>`;
};

ai_office.open_chat = function (agent, agent_name) {
	const d = new frappe.ui.Dialog({
		title: __("Chat with {0}", [agent_name || agent]),
		size: "large",
		fields: [
			{ fieldname: "log", fieldtype: "HTML" },
			{ fieldname: "text", fieldtype: "Small Text", label: __("Message") },
		],
		primary_action_label: __("Send"),
		primary_action(values) {
			if (!values.text) return;
			d.get_primary_btn().prop("disabled", true);
			frappe
				.call("ai_office.api.send_message", { agent, text: values.text })
				.then(() => {
					d.set_value("text", "");
					render();
				})
				.always(() => d.get_primary_btn().prop("disabled", false));
		},
	});

	const $log = d.fields_dict.log.$wrapper;
	$log.css({ "max-height": "55vh", "overflow-y": "auto", padding: "4px" });

	function bubble(m) {
		const mine = m.direction === "in";
		const text = frappe.utils.escape_html(m.content || "").replace(/\n/g, "<br>");
		return `<div style="display:flex;justify-content:${mine ? "flex-end" : "flex-start"};margin:6px 0">
			<div style="max-width:75%;padding:8px 12px;border-radius:12px;
				background:${mine ? "var(--blue-100, #dbeafe)" : "var(--gray-100, #f3f4f6)"};
				color:var(--text-color)">
				${text}
				<div class="text-muted small" style="margin-top:4px">${frappe.datetime.comment_when(m.creation)}</div>
			</div></div>`;
	}

	function render() {
		frappe.call("ai_office.api.get_chat", { agent }).then((r) => {
			const rows = r.message || [];
			$log.html(
				rows.length
					? rows.map(bubble).join("")
					: `<div class="text-muted text-center" style="padding:24px">${__("No messages yet.")}</div>`
			);
			$log.scrollTop($log[0].scrollHeight);
		});
	}

	const on_update = (data) => {
		if (data && data.agent === agent) render();
	};
	frappe.realtime.on("ai_office_chat", on_update);
	d.onhide = () => frappe.realtime.off("ai_office_chat", on_update);

	d.show();
	render();
};

// ---------------------------------------------------------------------------
// "Calls" from the General Manager agent: pop-up + short ringtone (WebAudio, no audio files).
// ---------------------------------------------------------------------------

ai_office.ring = function () {
	try {
		const ctx = new (window.AudioContext || window.webkitAudioContext)();
		[0, 0.35, 1.2, 1.55].forEach((t) => {
			const osc = ctx.createOscillator();
			const gain = ctx.createGain();
			osc.frequency.value = t % 1.2 < 0.3 ? 880 : 660;
			gain.gain.setValueAtTime(0.0001, ctx.currentTime + t);
			gain.gain.exponentialRampToValueAtTime(0.2, ctx.currentTime + t + 0.02);
			gain.gain.exponentialRampToValueAtTime(0.0001, ctx.currentTime + t + 0.3);
			osc.connect(gain).connect(ctx.destination);
			osc.start(ctx.currentTime + t);
			osc.stop(ctx.currentTime + t + 0.32);
		});
		setTimeout(() => ctx.close(), 2500);
	} catch (e) {
		// Browsers may block audio until the user has interacted with the page.
	}
};

$(document).on("app_ready", () => {
	frappe.realtime.on("ai_office_call", (data) => {
		if (!data) return;
		ai_office.ring();
		const d = new frappe.ui.Dialog({
			title: __("📞 {0} is calling", [frappe.utils.escape_html(data.agent_name || data.agent)]),
			fields: [{ fieldtype: "HTML", fieldname: "msg" }],
			primary_action_label: __("Open the office"),
			primary_action() {
				d.hide();
				frappe.set_route("ai-office-3d");
			},
			secondary_action_label: __("Chat"),
			secondary_action() {
				d.hide();
				ai_office.open_chat(data.agent, data.agent_name);
			},
		});
		d.fields_dict.msg.$wrapper.html(
			`<div style="white-space:pre-wrap">${frappe.utils.escape_html(data.summary || "")}</div>`
		);
		d.show();
	});
});
