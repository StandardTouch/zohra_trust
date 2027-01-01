// Company mode (spec 11): the server holds the company of this login session. A tab only remembers what it
// last heard, says so on every request, and is refused when that is out of date.
(() => {
	const PING = "zohra_company_ping"; // tells other tabs to ask the server again; carries no company
	const HOME = "/desk/zohra-trust";
	const SHELL = "Trust Operations";
	const SPECIAL_FIELDS = { "Student Enrollment": "unit", "Trust Student": "home_unit" };
	const DAILY = [
		["Home", "Zohra Trust", "Workspace", "home"],
		["Students", "Trust Student", "DocType", "users"],
		["Student Enrollment", "Student Enrollment", "DocType", "user-check"],
		["Attendance", "Boarding Attendance", "DocType", "calendar-check"],
		["Purchase Invoice", "Purchase Invoice", "DocType", "shopping-cart"],
		["Material Consumption", "Material Consumption", "DocType", "package-minus"],
		["Cash Bank Voucher", "Cash Bank Voucher", "DocType", "wallet"],
		["Food Expenditure Statement", "Food Expenditure Statement", "DocType", "utensils"],
		["Result Sheet", "Result Sheet of Inmates", "DocType", "graduation-cap"],
		["Receipts and Payments", "Receipts and Payments Account", "Report", "chart-column"],
		["Report Pack", "Report Pack", "DocType", "file-text"],
		["Classes", "Trust Class", "DocType", "list"],
		["Settings", "Trust Settings", "DocType", "settings"],
	];
	const FALLBACK_COLOUR = "#c2410c"; // a company with no unit profile
	// this tab's belief: {company, revision, mode, units, setup, message}
	let tab = {};
	const active = () => tab.company;
	const same_origin = (url) => new URL(url, location.href).origin === location.origin;
	const initials = (name) => name.split(/\s+/).map((word) => word[0]).join("").slice(0, 3);
	const own_headers = () =>
		tab.company ? { "X-Zohra-Company": encodeURIComponent(tab.company), "X-Zohra-Revision": tab.revision } : {};

	// every request says what this tab believes: jQuery, file uploads and plain XMLHttpRequest alike
	const { open, send } = XMLHttpRequest.prototype;
	XMLHttpRequest.prototype.open = function (method, url, ...rest) {
		this.zohra_url = url;
		return open.call(this, method, url, ...rest);
	};
	XMLHttpRequest.prototype.send = function (body) {
		if (this.zohra_url && same_origin(this.zohra_url))
			Object.entries(own_headers()).forEach(([name, value]) => this.setRequestHeader(name, value));
		return send.call(this, body);
	};

	const real_fetch = window.fetch.bind(window);
	window.fetch = (input, init) => {
		if (!tab.company || !same_origin(input.url || input)) return real_fetch(input, init);
		const headers = new Headers((init && init.headers) || input.headers);
		Object.entries(own_headers()).forEach(([name, value]) => headers.set(name, value));
		return real_fetch(input, { ...init, headers });
	};

	const fetch_state = () => frappe.xcall("zohra_trust.api.company.state", {}, "GET");

	// keep the list or report being looked at; a single record belongs to the old company, so go home
	function reload() {
		const view = frappe.get_route()[0];
		location.assign(view === "List" || view === "query-report" ? location.pathname : HOME);
	}

	function select(company, revision) {
		return frappe
			.xcall("zohra_trust.api.company.switch", { company, revision })
			.then((selected) => {
				Object.assign(tab, selected);
				localStorage.setItem(PING, Date.now());
				return selected;
			});
	}

	const choose = (name) => select(name, tab.revision).then(reload);

	// A first choice needs no question; leaving a company does
	function shift(name) {
		if (!active()) return choose(name);
		if (name === active()) return;
		let message = __("Do you want to shift to {0}?", [frappe.utils.escape_html(name)]);
		if (window.cur_frm && cur_frm.is_dirty()) message += `<br>${__("Unsaved entries on this screen will be lost.")}`;
		frappe.confirm(message, () => choose(name));
	}

	function rows(state, target) {
		const add = (name, colour, logo) => {
			const row = $('<button type="button" class="zohra-row"><i></i><span></span><em></em></button>')
				.on("click", () => shift(name))
				.appendTo(target);
			const mark = row.find("i").css("background-color", colour);
			if (logo) mark.css("background-image", `url("${encodeURI(logo)}")`);
			else mark.text(initials(name));
			row.find("span").text(name);
			row.find("em").text(name === active() ? "✓" : "");
		};
		state.units.forEach((unit) => add(unit.name, unit.colour || FALLBACK_COLOUR, unit.logo));
		if (state.setup && state.setup.length) {
			$('<div class="text-muted zohra-heading"></div>').text(__("Setup only (no entries)")).appendTo(target);
			state.setup.forEach((name) => add(name, "#525252"));
		}
	}

	// First choice after login: a small list that cannot be skipped. Later changes: a menu under the name tab.
	function pick() {
		if ($(".zohra-menu").length) return $(".zohra-menu").remove();
		fetch_state().then((state) => {
			if (active()) {
				const menu = $('<div class="zohra-menu"></div>').appendTo(document.body);
				rows(state, menu);
				setTimeout(() => $(document).one("click", () => menu.remove()));
				return;
			}
			const choices = state.units.length + (state.setup || []).length;
			const dialog = new frappe.ui.Dialog({
				title: __("Choose a company"),
				size: "small",
				static: !!state.units.length,
				fields: [{ fieldtype: "HTML", fieldname: "list" }],
			});
			rows(state, dialog.fields_dict.list.$wrapper);
			const note = state.message || (!choices && __("No unit is ready yet. A System Manager can see why in Trust Settings, button Check units."));
			if (note) $('<p class="text-muted"></p>').text(note).appendTo(dialog.fields_dict.list.$wrapper);
			dialog.show();
		});
	}

	// The session's company changed under this tab. Nothing on screen is thrown away without asking.
	let recovering = false;
	function company_changed() {
		if (recovering) return;
		recovering = true;
		fetch_state().then((state) => {
			if (!(window.cur_frm && cur_frm.is_dirty())) return location.assign(HOME);
			const mine = tab.company;
			// switched away and back: the same company, but this screen is older than the selection
			const back = state.company === mine;
			const dialog = new frappe.ui.Dialog({
				title: __("Company changed"),
				static: true,
				fields: [{ fieldtype: "HTML", fieldname: "text" }],
				primary_action_label: back ? __("Continue in {0}", [mine]) : __("Switch back to {0}", [mine]),
				primary_action: () =>
					(back ? Promise.resolve(Object.assign(tab, { revision: state.revision })) : select(mine, state.revision)).then(() => {
						recovering = false;
						dialog.hide();
						frappe.show_alert(__("You are back in {0}. Save your entry.", [frappe.utils.escape_html(mine)]));
					}),
				secondary_action_label: __("Discard and reload"),
				secondary_action: () => location.assign(HOME),
			});
			dialog.fields_dict.text.$wrapper.text(
				__("This screen belongs to {0}. The session now works in {1}. Your unsaved entries are still here.", [mine, state.company || "-"])
			);
			dialog.show();
		});
	}

	// The company field of every form is the active company and cannot be changed
	$(document).on("form-refresh", (event, frm) => {
		const field = SPECIAL_FIELDS[frm.doctype] || "company";
		const df = frappe.meta.get_docfield(frm.doctype, field);
		if (!active() || !df || df.options !== "Company" || ["Company", "Trust School"].includes(frm.doctype)) return;
		if (frm.is_new() && frm.doc[field] !== active()) frm.set_value(field, active());
		frm.set_df_property(field, "read_only", 1);
	});

	// A report's company filter shows the active company and cannot be changed. The server checks it again.
	function lock_report_company(tries = 12) {
		const [view, name] = frappe.get_route() || []; // null while the first page is still routing
		if (!active() || view !== "query-report") return;
		const report = frappe.query_report;
		const filter = report && report.report_name === name && (report.filters || []).find((f) => f.df.fieldname === "company");
		if (filter) {
			if (filter.get_value() !== active()) filter.set_value(active());
			if (!filter.df.read_only) {
				filter.df.read_only = 1;
				filter.refresh();
			}
		}
		// the filters are built, and may be rebuilt from saved values, after the route changes
		if (tries) setTimeout(() => lock_report_company(tries - 1), 500);
	}

	// The same sidebar on every screen, so the way back to daily work never disappears
	function pin_sidebar() {
		const sidebar = frappe.boot.module_sidebars && frappe.boot.module_sidebars[SHELL];
		if (!sidebar || !frappe.ui.Sidebar) return;
		const template = sidebar.items.find((item) => item.link_to === "Trust Student");
		if (!template) return;
		// a link the user cannot open would only answer "Not permitted"
		const allowed = DAILY.filter(([, link_to, link_type]) => link_type !== "DocType" || frappe.model.can_read(link_to));
		sidebar.items = allowed.map(([label, link_to, link_type, icon]) => ({
			...template,
			name: `zohra-${link_to}`,
			label: __(label),
			link_to,
			link_type,
			icon,
		}));
		frappe.ui.Sidebar.prototype.shell_for_current_route = () => SHELL;
		// app_ready fires while the desk is still being built: redraw once it exists
		setTimeout(() => {
			const panel = frappe.app && frappe.app.sidebar;
			if (!panel) return;
			panel.current_module = null;
			panel.setup(SHELL);
		});
	}

	function wear(colour) {
		document.documentElement.style.setProperty("--zohra-colour", colour);
		const style = `
			.zohra-frame { position: fixed; inset: 0; border: 4px solid ${colour}; pointer-events: none; z-index: 2000; }
			.zohra-company { position: fixed; top: 0; left: 50%; transform: translateX(-50%); z-index: 1030; border: 0;
				border-radius: 0 0 12px 12px; padding: 6px 24px 8px; background: ${colour}; color: #fff; font-weight: 600; font-size: 14px; }
			.btn-primary, .btn-primary:hover, .btn-primary:focus, .btn-primary:active { background: ${colour} !important; border-color: ${colour} !important; color: #fff !important; }`;
		$("<style></style>").text(style).appendTo(document.head);
		$('<div class="zohra-frame"></div>').appendTo(document.body);
		$('<button type="button" class="zohra-company"></button>')
			.text(`${active()}  ▾`)
			.attr("title", __("Change company"))
			.on("click", pick)
			.appendTo(document.body);
	}

	window.addEventListener("storage", (event) => {
		if (event.key !== PING || !tab.revision) return;
		fetch_state().then((state) => state.revision !== tab.revision && company_changed());
	});

	$(document).on("ajaxError", (event, xhr, options) => {
		if (xhr.status === 409 && (xhr.responseText || "").includes("CompanyChanged")) return company_changed();
		// a record of another company is not drawn, so closing the message must not leave a blank page
		if (!options.url.includes("frappe.desk.form.load.getdoc")) return;
		if (xhr.status === 403 || (xhr.responseText || "").includes("Wrong Company"))
			$(document).one("hidden.bs.modal", () => frappe.set_route("zohra-trust"));
	});

	$(document).on("app_ready", () => {
		$("<style></style>")
			.text(
				`.zohra-menu { position: fixed; top: 40px; left: 50%; transform: translateX(-50%); z-index: 2001; min-width: 280px; padding: 6px;
					background: var(--surface-white, #fff); border: 1px solid var(--border-color); border-radius: 10px; box-shadow: var(--shadow-lg); }
				.zohra-row { display: flex; align-items: center; gap: 10px; width: 100%; padding: 8px 10px; border: 0; border-radius: 6px;
					background: none; text-align: left; font-size: 14px; color: var(--text-color); }
				.zohra-row:hover, .zohra-row:focus-visible { background: var(--control-bg); }
				.zohra-heading { padding: 10px 10px 4px; font-size: 12px; }
				.zohra-row i { width: 28px; height: 28px; border-radius: 50%; display: flex; align-items: center; justify-content: center; font-style: normal; font-size: 11px; font-weight: 600; color: #fff; background-size: cover; flex: none; } .zohra-row span { flex: 1; } .zohra-row em { font-style: normal; }`
			)
			.appendTo(document.head);
		tab = frappe.boot.zohra || {}; // known before any screen can save
		// ERPNext's trees offer every company of the user in their filter; only the active one can be read
		const tree_options = window.erpnext && erpnext.utils.get_tree_options;
		if (tree_options)
			erpnext.utils.get_tree_options = function (option) {
				return option === "company" && active() ? [active()] : tree_options.call(this, option);
			};
		fetch_state().then((state) => {
			tab = state;
			if (!active()) return pick();
			// new forms start in the active company; the stored user default is not touched
			frappe.boot.user.defaults.company = active();
			frappe.router.on("change", () => lock_report_company());
			lock_report_company();
			pin_sidebar();
			wear((state.units.find((unit) => unit.name === active()) || {}).colour || FALLBACK_COLOUR);
		});
	});
})();
