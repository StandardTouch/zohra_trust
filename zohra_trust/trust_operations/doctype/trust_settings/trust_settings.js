// Admin-only unit setup: preview first, then create. The server checks the role again.
frappe.ui.form.on("Trust Settings", {
	refresh(frm) {
		if (!frappe.user.has_role("System Manager")) return;
		frm.add_custom_button(__("Set up a unit"), () => zohra_unit_dialog(frm));
		frm.add_custom_button(__("Check units"), () => zohra_check_units());
	},
});

const zohra_list = (title, rows) =>
	rows.length ? `<h5>${title}</h5><ul>${rows.map((row) => `<li>${frappe.utils.escape_html(row)}</li>`).join("")}</ul>` : "";

function zohra_check_units() {
	frappe.call("zohra_trust.api.company.check_units").then(({ message }) => {
		const units = message.units
			.map((unit) => zohra_list(
				`${frappe.utils.escape_html(unit.company)}: ${unit.problems.length ? __("Not ready") : __("Ready")}`,
				[...unit.problems, ...unit.notes]
			) || `<h5>${frappe.utils.escape_html(unit.company)}: ${__("Ready")}</h5>`)
			.join("");
		frappe.msgprint({ title: __("Units"), message: zohra_list(__("To review"), message.review) + units || __("No units yet.") });
	});
}

function zohra_unit_dialog(frm) {
	if (!frm.doc.root_company || frm.is_dirty()) return frappe.msgprint(__("Choose the Parent Company and save first."));
	const residents = "eval:doc.tracks_residents";
	const dialog = new frappe.ui.Dialog({
		title: __("Set up a unit under {0}", [frm.doc.root_company]),
		fields: [
			{ fieldname: "company", fieldtype: "Data", label: __("Unit name"), reqd: 1 },
			{ fieldname: "abbr", fieldtype: "Data", label: __("Short code"), reqd: 1 },
			{ fieldname: "unit_type", fieldtype: "Select", label: __("Unit type"), reqd: 1, options: "\nHostel\nDestitute Home\nSchool\nITI" },
			{ fieldname: "tracks_residents", fieldtype: "Check", label: __("Has students living in it") },
			{ fieldname: "tracks_food_statement", fieldtype: "Check", label: __("Makes a food statement") },
			{ fieldname: "tracks_results", fieldtype: "Check", label: __("Enters exam results") },
			{ fieldname: "sanctioned_strength", fieldtype: "Int", label: __("Sanction strength"), mandatory_depends_on: residents, depends_on: residents },
			{ fieldname: "receives_grant", fieldtype: "Check", label: __("Receives a grant"), default: 1, depends_on: residents },
			{ fieldname: "grant_rate", fieldtype: "Currency", label: __("Grant per student per month"), depends_on: "eval:doc.tracks_residents && doc.receives_grant", mandatory_depends_on: "eval:doc.tracks_residents && doc.receives_grant" },
			{ fieldname: "effective_from", fieldtype: "Date", label: __("Sanction from"), mandatory_depends_on: residents, depends_on: residents },
			{ fieldname: "order_reference", fieldtype: "Small Text", label: __("Sanction order"), depends_on: residents },
			{ fieldname: "bank_name", fieldtype: "Data", label: __("Bank name"), description: __("Needed for a new bank account") },
			// filled by the preview: a Link search would be filtered to the company the administrator is working in
			{ fieldname: "bank_account", fieldtype: "Select", label: __("Existing bank ledger account"), hidden: 1 },
			{ fieldname: "letter_head", fieldtype: "Link", label: __("Letter Head"), options: "Letter Head" },
			{ fieldname: "colour", fieldtype: "Color", label: __("Colour") },
			{ fieldname: "preview", fieldtype: "HTML" },
		],
		primary_action_label: __("Preview"),
		primary_action: (values) => {
			const args = { ...values };
			delete args.preview;
			frappe.call("zohra_trust.api.company.preview_unit", { values: args }).then(({ message }) => {
				dialog.fields_dict.preview.$wrapper.html(
					zohra_list(__("Fix these first"), message.blocking) +
						zohra_list(__("Will be added or repaired"), message.repair) +
						zohra_list(__("Warnings"), message.warnings) +
						zohra_list(__("Kept as it is"), message.preserved)
				);
				if (message.bank_choices) {
					dialog.set_df_property("bank_account", "options", ["", ...message.bank_choices]);
					dialog.set_df_property("bank_account", "hidden", 0);
				}
				if (message.blocking.length) return;
				frappe.confirm(__("Set up {0} now?", [frappe.utils.escape_html(message.company)]), () =>
					frappe.call({ method: "zohra_trust.api.company.setup_unit", args: { values: args }, freeze: true }).then(() => {
						dialog.hide();
						frappe.msgprint(__("{0} is ready. Reload to see it in the company list.", [frappe.utils.escape_html(message.company)]));
					})
				);
			});
		},
	});
	dialog.show();
}
