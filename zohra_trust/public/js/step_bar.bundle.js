// Step bar (spec 12): shows on top of a form what has been done and what to do next.
(() => {
	const has_items = (frm) => (frm.doc.items || []).some((row) => row.item_code && row.qty > 0);
	const saved = (frm) => !frm.is_new() && !frm.is_dirty();
	// items kept in the store: a bill for them must update stock, or the food never reaches the store
	const stock_items = new Set();
	// accounts that also need the name of a supplier or employee
	const party_accounts = new Set();

	// The first thing still wrong with the items of a bill, or null
	function bill_problem(frm) {
		const rows = (frm.doc.items || []).filter((row) => row.item_code);
		if (!rows.length) return __("Add each item with quantity and rate.");
		for (const row of rows) {
			if (!row.qty) return __("Row {0}: give the quantity of {1}.", [row.idx, row.item_code]);
			if (!(row.rate > 0)) return __("Row {0}: give the rate of {1}.", [row.idx, row.item_code]);
			if (!stock_items.has(row.item_code)) continue;
			if (!frm.doc.update_stock) return __('{0} is food for the store: tick "Update Stock".', [row.item_code]);
			if (!row.warehouse && !frm.doc.set_warehouse) return __('Choose the store in "Set Accepted Warehouse".');
		}
		return null;
	}

	// nothing is filled for the user: cash, bank, cheque and pay-later purchases all happen
	const payment_done = (frm) => (frm.doc.is_paid ? !!(frm.doc.mode_of_payment && frm.doc.cash_bank_account) : saved(frm));
	function payment_hint(frm) {
		if (!frm.doc.is_paid)
			return __('Paid now? Tick "Is Paid", open the "Payments" tab, click the "Payments" heading and choose Cash or Cheque. Paying later? Leave it unticked. Then press "Save".');
		if (!frm.doc.mode_of_payment) return __('Open the "Payments" tab, click the "Payments" heading and choose how you paid: Cash, Cheque, Bank Draft or Wire Transfer.');
		return __('Open the "Payments" tab, click the "Payments" heading and choose the "Cash/Bank Account".');
	}

	// the first thing still missing on a voucher's account and amount, or null
	function voucher_problem(frm) {
		// the form starts on Receipt by itself, so say which way the money goes
		if (!frm.doc.account_head)
			return frm.doc.voucher_type === "Payment"
				? __('Money paid out. Choose the "Account Head", for example Salaries.')
				: __('Money received. (Paid money? Change "Voucher Type" to Payment.) Then choose the "Account Head", for example Govt. grant.');
		if (!(frm.doc.amount > 0)) return __("Type the amount. It must be above zero.");
		if (party_accounts.has(frm.doc.account_head) && !(frm.doc.party_type && frm.doc.party)) return __('Choose the "Party Type" and the "Party".');
		return null;
	}
	const money_done = (frm) => !!(frm.doc.voucher_type && frm.doc.mode && (frm.doc.mode !== "Bank" || frm.doc.bank_account));
	const money_hint = (frm) =>
		frm.doc.mode === "Bank"
			? __('Choose the "Bank Account".')
			: __('Money received or paid? Choose "Receipt" or "Payment", then "Cash" or "Bank".');

	const filled = (frm) => (frm.doc.rows || []).some((row) => row.enrollment);
	const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
	// The first thing wrong with the school days, or null
	function school_days_problem(frm) {
		const rows = frm.doc.school_days || [];
		const ask = __('Under "School Days", press "Add row" for each school: choose the school and the days it ran.');
		if (!rows.length) return ask;
		const limit = new Date(frm.doc.year, MONTHS.indexOf(frm.doc.month) + 1, 0).getDate();
		for (const row of rows) {
			if (!row.school) return ask;
			if (row.working_days > limit) return __("{0} has only {1} days. Correct the days of {2}.", [__(frm.doc.month), limit, row.school]);
			// a school may run 0 days in a vacation month, so filled rows also finish this step
			if (!(row.working_days > 0) && !filled(frm)) return __("Type the days {0} ran.", [row.school]);
		}
		return null;
	}
	// after school days are corrected, the girls still carry the old figure
	const stale_rows = (frm) => (frm.doc.rows || []).some((row) => row.school_days_present > row.school_working_days
		|| (frm.doc.school_days || []).some((day) => day.school === row.school && row.school_days_present > day.working_days));
	const girls_hint = (frm) =>
		filled(frm) ? __('School days changed. Press "Fill Girls" again.') : __('Press "Fill Girls". The list of girls appears below.');

	// lines filled for another month, or no earlier statement to carry the balance from
	const other_month = (frm) => !!frm.doc.period_start
		&& (moment(frm.doc.period_start).month() !== MONTHS.indexOf(frm.doc.month) || moment(frm.doc.period_start).year() !== frm.doc.year);
	function fill_problem(frm) {
		if (!(frm.doc.lines || []).length) return __('Press "Fill". Purchases and consumption of the month appear below.');
		if (other_month(frm)) return __('Month changed. Press "Fill" again.');
		if (!frm.doc.is_opening && !frm.doc.previous_statement)
			return __('No earlier statement is submitted. Submit it first. If this is the very first one, tick "Is Opening" and press "Fill" again.');
		return null;
	}

	// a month may be skipped on purpose, so this only warns. Statement names end in year-month.
	function food_save_hint(frm) {
		const last = moment([frm.doc.year, MONTHS.indexOf(frm.doc.month)]).subtract(1, "month").format("YYYY-MM");
		const previous = frm.doc.previous_statement;
		if (!frm.doc.is_opening && previous && !previous.includes(last))
			return __('Last submitted statement is {0}, not last month. Check that no month is missing. Then press "Save".', [previous]);
		return __('Check expenditure and balance of each item. Then press "Save".');
	}

	// exams whose results move the girls to the next class
	const final_exams = new Set();
	const is_final = (frm) => final_exams.has(frm.doc.exam);
	function marks_problem(frm) {
		const rows = frm.doc.rows || [];
		const left = rows.filter((row) => !row.result);
		if (left.length) return __('Give marks and "Result" of each girl (scroll the table sideways). {0} left, first: row {1}, {2}.', [left.length, left[0].idx, left[0].student_name]);
		const wrong = rows.find((row) => row.marks_obtained < 0 || row.marks_obtained > row.max_marks);
		if (wrong) return __("Row {0}: marks must be between 0 and {1}.", [wrong.idx, wrong.max_marks]);
		// marks start at 0, so a pass with 0 means they were not typed
		const empty = rows.find((row) => row.result === "Pass" && !row.marks_obtained);
		return empty ? __("Row {0}: {1} passed but has no marks. Type the marks.", [empty.idx, empty.student_name]) : null;
	}
	// filled by the system on "Save", except for absent girls and girls finishing the last class
	function next_class_problem(frm) {
		for (const row of frm.doc.rows || []) {
			if (!row.promotion_action) return __('Row {0}: choose the "Promotion Action" of {1}. Then press "Save".', [row.idx, row.student_name]);
			if (row.promotion_action === "Complete" && !row.leaving_destination)
				return __('Row {0}: choose the "Leaving Destination" of {1}. Then press "Save".', [row.idx, row.student_name]);
		}
		return null;
	}

	function period_problem(frm) {
		if (!(frm.doc.company && frm.doc.from_date && frm.doc.to_date)) return __('Choose "From Date" and "To Date" of the half year. Then press "Save".');
		if (frm.doc.to_date < frm.doc.from_date) return __('"To Date" is before "From Date". Correct the dates.');
		if (!(frm.doc.letter_date && frm.doc.place)) return __('Fill "Letter date" and "Place". They are printed on the letter. Then press "Save".');
		return null;
	}

	const save = { label: __("Save"), hint: __('Press "Save". After that, press "Submit".'), done: saved };
	const submitted = { label: __("Submit"), hint: __('Check once more, then press "Submit".'), done: (frm) => frm.doc.docstatus === 1 };

	// A new screen needs only its list of steps here: label, one sentence, and when the step is done.
	const STEPS = {
		"Material Consumption": [
			{ label: __("Date"), hint: __("Choose the date."), done: (frm) => !!frm.doc.posting_date },
			{ label: __("Items"), hint: __('Press "Copy Yesterday" or add the items, then check the quantities.'), done: has_items },
			save,
			submitted,
		],
		"Boarding Attendance": [
			{ label: __("Month"), hint: __('Choose the "Month" and "Year".'), done: (frm) => !!(frm.doc.company && frm.doc.month && frm.doc.year) },
			{ label: __("School days"), hint: school_days_problem, done: (frm) => !school_days_problem(frm) },
			{ label: __("Girls"), hint: girls_hint, done: (frm) => filled(frm) && !stale_rows(frm) },
			{ ...save, hint: __('Change only the girls who were absent and write the reason. Then press "Save".') },
			submitted,
		],
		"Food Expenditure Statement": [
			{ label: __("Month"), hint: __('Choose the "Month" and "Year".'), done: (frm) => !!(frm.doc.company && frm.doc.month && frm.doc.year) },
			{ label: __("Fill"), hint: fill_problem, done: (frm) => !fill_problem(frm) },
			{ ...save, hint: food_save_hint },
			submitted,
		],
		"Result Sheet of Inmates": [
			{ label: __("Exam"), hint: __('Choose the "Academic Year" and the "Exam".'), done: (frm) => !!(frm.doc.company && frm.doc.academic_year && frm.doc.exam) },
			{ label: __("Students"), hint: __('Press "Fill Students". The girls appear below.'), done: filled },
			{ label: __("Marks"), hint: marks_problem, done: (frm) => !marks_problem(frm) },
			save,
			{ label: __("Next class"), when: is_final, hint: next_class_problem, done: (frm) => !next_class_problem(frm) },
			submitted,
			{ label: __("Promote"), when: is_final, after_submit: true, done: (frm) => !!frm.doc.promotion_done,
				hint: __('Press "Promote" to make next year\'s enrollments. It cannot be undone.') },
		],
		// "Preview" and "Download PDF" mark the form; see report_pack.js
		"Report Pack": [
			{ label: __("Period"), hint: period_problem, done: (frm) => !period_problem(frm) },
			{ ...save, hint: __('Press "Save".') },
			{ label: __("Preview"), hint: __('Press "Preview". Read the list "To fix before filing".'), done: (frm) => !!frm.doc.__previewed },
			{ label: __("Download PDF"), hint: __('Fix what the preview listed. Then press "Download PDF".'), done: (frm) => !!frm.doc.__downloaded },
		],
		"Cash Bank Voucher": [
			{ label: __("Type"), hint: money_hint, done: money_done },
			{ label: __("Account and amount"), hint: voucher_problem, done: (frm) => !voucher_problem(frm) },
			save,
			submitted,
		],
		"Purchase Invoice": [
			{ label: __("Supplier"), hint: __("Choose the shop or supplier."), done: (frm) => !!frm.doc.supplier },
			{ label: __("Items"), hint: bill_problem, done: (frm) => !bill_problem(frm) },
			{ label: __("Payment"), hint: payment_hint, done: payment_done },
			save,
			submitted,
		],
	};

	// what is left after every step is done
	const due = (frm) => (frm.doctype === "Purchase Invoice" && !frm.doc.is_return && frm.doc.outstanding_amount) || 0;
	function after_done(frm) {
		return due(frm) > 0 ? __('Bill recorded. {0} still to pay: press "Create", then "Payment".', [format_currency(due(frm))]) : __("All done.");
	}

	function draw(frm) {
		if (!frm || !STEPS[frm.doctype]) return;
		const steps = STEPS[frm.doctype].filter((step) => !step.when || step.when(frm));
		$(frm.layout.wrapper).children(".zohra-steps").remove();
		if (frm.doc.docstatus === 2) return;
		// a submitted entry is finished, whatever the fields say
		const submitted_now = frm.doc.docstatus === 1;
		// a submitted bill that is not paid stays on its Payment step
		const unpaid = submitted_now && due(frm) > 0;
		const found = unpaid
			? steps.findIndex((step) => step.done === payment_done)
			: steps.findIndex((step) => (!submitted_now || step.after_submit) && !step.done(frm));
		const current = found === -1 ? steps.length : found;
		const bar = $('<div class="zohra-steps" aria-live="polite"><ol></ol><p></p></div>');
		steps.forEach((step, i) => {
			const done = i !== current && (i < current || submitted_now);
			const item = $("<li><i></i><span></span></li>")
				.addClass(done ? "done" : i === current ? "current" : "")
				.appendTo(bar.find("ol"));
			if (i === current) item.attr("aria-current", "step");
			item.find("i").text(done ? "✓" : i + 1);
			item.find("span").text(step.label);
		});
		const step = unpaid ? null : steps[current];
		const hint = step && (typeof step.hint === "function" ? step.hint(frm) : step.hint);
		bar.find("p").text(step ? __("Next: {0}", [hint]) : after_done(frm));
		bar.prependTo(frm.layout.wrapper);
	}

	const redraw = () => setTimeout(() => draw(window.cur_frm));

	$(document).on("form-refresh", (event, frm) => {
		if (!STEPS[frm.doctype]) return;
		$(frm.wrapper).off(".zohra_steps").on("dirty.zohra_steps zohra-steps.zohra_steps", () => draw(frm));
		draw(frm);
	});

	$(document).on("app_ready", () => {
		frappe.db.get_list("Trust Exam", { filters: { is_final: 1 }, fields: ["name"], limit: 0 }).then((exams) => {
			exams.forEach((exam) => final_exams.add(exam.name));
			redraw();
		});
		frappe.db.get_list("Account", { filters: { account_type: ["in", ["Payable", "Receivable"]] }, fields: ["name"], limit: 0 }).then((accounts) => {
			accounts.forEach((account) => party_accounts.add(account.name));
			redraw();
		});
		frappe.db.get_list("Item", { filters: { is_stock_item: 1 }, fields: ["name"], limit: 0 }).then((items) => {
			items.forEach((item) => stock_items.add(item.name));
			redraw();
		});
		["Material Consumption", "Material Consumption Item", "Purchase Invoice", "Purchase Invoice Item", "Cash Bank Voucher", "Boarding Attendance", "Register School Days", "Attendance Row", "Food Expenditure Statement", "Food Expenditure Statement Line", "Result Sheet of Inmates", "Result Row", "Report Pack", "Report Pack Page"].forEach((doctype) => frappe.model.on(doctype, "*", redraw));
		$("<style></style>")
			.text(
				`.zohra-steps { padding: 12px 20px; border-bottom: 1px solid var(--border-color); }
				.zohra-steps ol { display: flex; flex-wrap: wrap; gap: 8px; list-style: none; margin: 0 0 8px; padding: 0; }
				.zohra-steps li { display: flex; align-items: center; gap: 8px; flex: 1; min-width: 130px; color: var(--text-muted);
					padding-bottom: 6px; border-bottom: 3px solid var(--border-color); }
				.zohra-steps i { display: inline-flex; align-items: center; justify-content: center; width: 24px; height: 24px; border-radius: 50%;
					background: var(--control-bg); font-style: normal; font-weight: 600; }
				.zohra-steps li.done, .zohra-steps li.current { color: var(--text-color); border-color: var(--zohra-colour, var(--primary)); }
				.zohra-steps li.done i, .zohra-steps li.current i { background: var(--zohra-colour, var(--primary)); color: #fff; }
				.zohra-steps li.current span { font-weight: 600; }
				.zohra-steps p { margin: 0; font-size: 14px; }`
			)
			.appendTo(document.head);
	});
})();
