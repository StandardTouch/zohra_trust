// "To do" list on the Zohra Trust home page, for the company chosen in this browser (spec 12)
(() => {
	const at_home = () => frappe.get_route().join("/") === "Workspaces/Zohra Trust";

	function open(line) {
		if (line.values) return frappe.new_doc(line.doctype, line.values);
		if (line.names.length === 1) return frappe.set_route("Form", line.doctype, line.names[0]);
		frappe.route_options = { name: ["in", line.names] };
		frappe.set_route("List", line.doctype, "List");
	}

	function show() {
		if (!at_home()) return;
		frappe.call("zohra_trust.api.pending_work.pending_work").then((r) => {
			const page = frappe.container.page;
			if (!at_home() || !page) return;
			const main = $(page).find(".layout-main-section");
			main.children(".zohra-todo").remove();
			const box = $('<div class="zohra-todo"><h5></h5></div>');
			box.find("h5").text(r.message.length ? __("To do") : __("Nothing is pending."));
			r.message.forEach((line) => {
				$('<button type="button" class="btn btn-default"></button>')
					.text(line.label)
					.on("click", () => open(line))
					.appendTo(box);
			});
			box.prependTo(main);
		});
	}

	$(document).on("app_ready", () => {
		$("<style></style>")
			.text(
				`.zohra-todo { max-width: 620px; margin: 16px auto; display: flex; flex-direction: column; gap: 8px; }
				.zohra-todo button { text-align: left; border-left: 4px solid var(--zohra-colour, var(--primary)); }`
			)
			.appendTo(document.head);
		// the workspace is drawn after the route changes
		const later = () => setTimeout(show, 800);
		frappe.router.on("change", later);
		later();
	});
})();
