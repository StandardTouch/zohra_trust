// Company mode (spec 11): all tabs of the browser work in one company and say so on every request.
// The whole screen wears that company's colour, so nobody has to read to know where they are.
(() => {
	const KEY = "zohra_company";
	const HEADER = "X-Zohra-Company";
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
	const active = () => localStorage.getItem(KEY);
	const same_origin = (url) => new URL(url, location.href).origin === location.origin;
	const initials = (name) => name.split(/\s+/).map((word) => word[0]).join("").slice(0, 3);

	$(document).on("ajaxSend", (event, xhr, options) => {
		if (active() && same_origin(options.url)) xhr.setRequestHeader(HEADER, encodeURIComponent(active()));
	});

	const real_fetch = window.fetch.bind(window);
	window.fetch = (input, init) => {
		if (!active() || !same_origin(input.url || input)) return real_fetch(input, init);
		const headers = new Headers((init && init.headers) || input.headers);
		headers.set(HEADER, encodeURIComponent(active()));
		return real_fetch(input, { ...init, headers });
	};

	const get_companies = () =>
		frappe
			.xcall("zohra_trust.api.company.units")
			.then(({ units, message }) => {
				const list = units.map((unit) => ({ ...unit, colour: unit.colour || FALLBACK_COLOUR }));
				list.message = message;
				return list;
			});

	function choose(name) {
		localStorage.setItem(KEY, name);
		location.assign(HOME);
	}

	// A first choice needs no question; leaving a company does
	function shift(name) {
		if (!active()) return choose(name);
		if (name === active()) return;
		let message = __("Do you want to shift to {0}?", [frappe.utils.escape_html(name)]);
		if (window.cur_frm && cur_frm.is_dirty()) message += `<br>${__("Unsaved entries on this screen will be lost.")}`;
		frappe.confirm(message, () => choose(name));
	}

	function rows(companies, target) {
		companies.forEach(({ name, colour, logo }) => {
			const row = $('<button type="button" class="zohra-row"><i></i><span></span><em></em></button>')
				.on("click", () => shift(name))
				.appendTo(target);
			const mark = row.find("i").css("background-color", colour);
			if (logo) mark.css("background-image", `url("${encodeURI(logo)}")`);
			else mark.text(initials(name));
			row.find("span").text(name);
			row.find("em").text(name === active() ? "✓" : "");
		});
	}

	// First choice after login: a small list that cannot be skipped. Later changes: a menu under the name tab.
	function pick() {
		if ($(".zohra-menu").length) return $(".zohra-menu").remove();
		get_companies().then((companies) => {
			if (active()) {
				const menu = $('<div class="zohra-menu"></div>').appendTo(document.body);
				rows(companies, menu);
				setTimeout(() => $(document).one("click", () => menu.remove()));
				return;
			}
			const dialog = new frappe.ui.Dialog({
				title: __("Choose a company"),
				size: "small",
				static: !!companies.length,
				fields: [{ fieldtype: "HTML", fieldname: "list" }],
			});
			rows(companies, dialog.fields_dict.list.$wrapper);
			const note = companies.message || (!companies.length && __("No unit is ready yet. A System Manager can see why in Trust Settings, button Check units."));
			if (note) $('<p class="text-muted"></p>').text(note).appendTo(dialog.fields_dict.list.$wrapper);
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

	// Another tab changed the company: follow it. A form with unsaved entries is not thrown away without asking.
	window.addEventListener("storage", (event) => {
		if (event.key !== KEY || !event.newValue) return;
		if (!(window.cur_frm && cur_frm.is_dirty())) return location.assign(HOME);
		const dialog = new frappe.ui.Dialog({
			title: __("Company changed to {0}", [frappe.utils.escape_html(event.newValue)]),
			static: true,
			fields: [{ fieldtype: "HTML", options: __("Unsaved entries on this screen will be lost.") }],
			primary_action_label: __("Reload"),
			primary_action: () => location.assign(HOME),
		});
		dialog.show();
	});

	// a record of another company is not drawn, so closing the message must not leave a blank page
	$(document).on("ajaxError", (event, xhr, options) => {
		if (!options.url.includes("frappe.desk.form.load.getdoc") || !(xhr.responseText || "").includes("Wrong Company")) return;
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
				.zohra-row i { width: 28px; height: 28px; border-radius: 50%; display: flex; align-items: center; justify-content: center; font-style: normal; font-size: 11px; font-weight: 600; color: #fff; background-size: cover; flex: none; } .zohra-row span { flex: 1; } .zohra-row em { font-style: normal; }`
			)
			.appendTo(document.head);
		if (!active()) return pick();
		// new forms start in the active company
		frappe.boot.user.defaults.company = active();
		pin_sidebar();
		get_companies().then((companies) => wear((companies.find((c) => c.name === active()) || {}).colour || FALLBACK_COLOUR));
	});
})();
