"""Fictional data for manual acceptance testing, for the site zohra-uat.localhost only. Nothing runs it by itself.

    bench --site zohra-uat.localhost execute zohra_trust.tests.uat_data.build --kwargs "{'password_file': '/path/outside/git'}"
    bench --site zohra-uat.localhost execute zohra_trust.tests.uat_data.expected

`build` needs `zohra_uat: 1` in the site config. It does everything once, in one transaction, and only reports on
later runs. Balances come from submitted documents; no ledger or Bin row is written directly.
"""

import os

import frappe
from frappe.utils import add_days, flt
from frappe.utils.password import update_password

from zohra_trust.setup import master_data
from zohra_trust.setup.create_unit import STOCK_ITEMS, create_unit, create_warehouse
from zohra_trust.tests.helpers import SCHOOLS, make_attendance, make_student

SITE = "zohra-uat.localhost"
DONE = "zohra_uat_seeded"
PARENT = "Zohra Trust"
TRUST_NAME = "ZOHRA TRUST (UAT, fictional data)"
FROM, TO = "2026-10-01", "2026-12-31"
MONTHS = (("October", "2026-10"), ("November", "2026-11"), ("December", "2026-12"))
# rice: kg left in the store, last purchase rate, kg cooked each week
UNITS = {
	"Zohra Minority Girls Hostel": dict(abbr="ZMH", type="Hostel", colour="#1d4ed8", students=42, strength=50, rice=(250, 52, 60), cash=300_000, bank=800_000),
	"Zohra Destitute Home": dict(abbr="ZDH", type="Destitute Home", colour="#15803d", students=36, strength=45, rice=(180, 48, 45), cash=250_000, bank=700_000),
	"Zohra Residential Centre - Demo": dict(abbr="ZRD", type="Hostel", colour="#7e22ce", students=31, strength=40, rice=(75, 55, 20), cash=200_000, bank=600_000),
}  # fmt: skip
MORE_ITEMS = [("Wheat Flour", "Food"), ("Rava", "Food"), ("Poha", "Food"), ("Tea Powder", "Food"), ("Turmeric", "Food"), ("Cumin", "Food"), ("Jaggery", "Food"), ("Soap Powder", "Detergent")]
SUPPLIERS = [f"UAT {name}" for name in ("Balaji Traders", "Crescent Provisions", "Deccan Grains", "Evergreen Vegetables", "Falcon Dairy", "Gulshan Oil Mills", "Hillside Fuels", "Indus Stationers", "Jasmine Soap Works", "Kaveri Meat Supply")]
# price per unit of each item; each unit pays a little differently
PRICE = {"Rice": 0, "Jawar": 38, "S. Oil": 120, "Daal": 110, "Sugar": 44, "Tamarind": 130, "Salt": 22, "G. Nut": 125, "Chilli": 210, "Condiments": 260,
	"Onion": 30, "C. Oil": 220, "T. Soap": 28, "W. Soap": 20, "Wheat Flour": 42, "Rava": 48, "Poha": 55, "Tea Powder": 320, "Turmeric": 190, "Cumin": 300,
	"Jaggery": 65, "Soap Powder": 90}  # fmt: skip
USERS = {
	"uat.accountant@example.com": ("Accountant", ("Data Entry", "Accounts User", "Accounts Manager", "Purchase User", "Purchase Manager", "Stock User", "Prepared Report User")),
	"uat.warden@example.com": ("Warden", ("Store", "Data Entry")),
	"uat.trustee@example.com": ("Trustee", ("Principal",)),
	"uat.auditor@example.com": ("Auditor", ("Auditor",)),
	"uat.sysmanager@example.com": ("System Manager", ("System Manager", "Accounts Manager", "Accounts User", "Purchase Manager", "Purchase User", "Purchase Master Manager", "Stock Manager", "Stock User", "Item Manager", "Principal", "Prepared Report User")),
}  # fmt: skip


def only_here():
	if frappe.local.site != SITE or not frappe.conf.get("zohra_uat"):
		frappe.throw(f"UAT data is only for {SITE} with zohra_uat set in its site config")


def build(password_file):
	only_here()
	frappe.set_user("Administrator")
	if not frappe.db.get_default(DONE):
		wizard()
		masters()
		for company, unit in UNITS.items():
			make_unit(company, unit)
		for number, (company, unit) in enumerate(UNITS.items()):
			trade(company, unit, number)
			residents(company, unit)
		users(password_file)
		frappe.db.set_default(DONE, 1)
		frappe.db.commit()
	expected()


def insert(submit=False, **values):
	doc = frappe.get_doc(values).insert()
	if submit:
		doc.submit()
	return doc


def wizard():
	"""What a person does in Frappe's setup wizard on a new site, plus the year before (our masters expect it)."""
	if not frappe.is_setup_complete():
		from frappe.desk.page.setup_wizard.setup_wizard import setup_complete

		setup_complete(
			{"language": "English", "country": "India", "timezone": "Asia/Kolkata", "currency": "INR", "company_name": PARENT, "company_abbr": "ZT",
			 "chart_of_accounts": "Standard", "fy_start_date": "2026-04-01", "fy_end_date": "2027-03-31", "full_name": "UAT Administrator", "email": "uat.admin@example.com"}
		)  # fmt: skip


def masters():
	if not frappe.db.exists("Fiscal Year", "2025-2026"):
		insert(doctype="Fiscal Year", year="2025-2026", year_start_date="2025-04-01", year_end_date="2026-03-31")
	master_data.make_masters()
	parent = frappe.get_doc("Company", PARENT)
	parent.is_group = 1
	parent.save()
	officers = [(f"UAT Member {n}", role, "B.A", "0000000000", "Fictional Town") for n, role in enumerate(("President", "Secretary", "Trustee"), 1)]
	master_data.set_trust(TRUST_NAME, "UAT-000", officers)
	frappe.db.set_single_value("Trust Settings", "root_company", PARENT)


def make_unit(company, unit):
	abbr = unit["abbr"]
	create_unit(
		company, abbr, unit_type=unit["type"], sanctioned_strength=unit["strength"], grant_rate=850, effective_from="2026-04-01",
		order_reference="UAT fictional order", bank_name="UAT Demo Bank", parent=PARENT, colour=unit["colour"],
		tracks={"tracks_residents": 1, "tracks_food_statement": 1, "tracks_results": 1},
	)  # fmt: skip
	root = frappe.db.get_value("Cost Center", {"company": company, "is_group": 1})
	insert(doctype="Cost Center", cost_center_name="Kitchen", company=company, parent_cost_center=root)
	create_warehouse("Kitchen Pantry", company, abbr)
	price_list = insert(doctype="Price List", price_list_name=f"UAT Buying {abbr}", buying=1, currency="INR", custom_company=company)
	values = {"default_bank_account": f"Bank - {abbr}"}
	frappe.db.set_value("Company", company, values)
	frappe.db.set_value("Trust Unit Profile", company, "unit_buying_price_list", price_list.name)

	for code, account in MORE_ITEMS:
		defaults = {"company": company, "expense_account": f"{account} - {abbr}", "default_warehouse": f"Hostel Store - {abbr}"}
		if frappe.db.exists("Item", code):
			item = frappe.get_doc("Item", code)
			item.append("item_defaults", defaults)
			item.save()
		else:
			order = len(STOCK_ITEMS) + [c for c, _a in MORE_ITEMS].index(code) + 1
			insert(doctype="Item", item_code=code, item_name=code, item_group="Hostel Ration", stock_uom="Kg", is_stock_item=1,
				custom_on_food_statement=1, custom_statement_order=order, item_defaults=[defaults])  # fmt: skip
	group = frappe.db.get_value("Supplier Group", {"is_group": 0})
	for name in SUPPLIERS:
		if not frappe.db.exists("Supplier", name):
			insert(doctype="Supplier", supplier_name=name, supplier_group=group)


def rate_of(item, month, number):
	"""Purchase rate: rice rises by one rupee a month to the unit's last rate, the rest differ by unit."""
	if item == "Rice":
		return list(UNITS.values())[number]["rice"][1] - (2 - month)
	return PRICE[item] + number * 2 + month


def trade(company, unit, number):
	abbr = unit["abbr"]
	store, cash, bank = f"Hostel Store - {abbr}", f"Cash - {abbr}", f"Bank - {abbr}"
	bank_account = frappe.db.get_value("Bank Account", {"company": company, "is_company_account": 1})
	price_list = f"UAT Buying {abbr}"
	insert(True, doctype="Journal Entry", company=company, posting_date="2026-09-30", is_opening="Yes", voucher_type="Opening Entry",
		user_remark="UAT opening balances", accounts=[
			{"account": cash, "debit_in_account_currency": unit["cash"]},
			{"account": bank, "debit_in_account_currency": unit["bank"]},
			{"account": f"Temporary Opening - {abbr}", "credit_in_account_currency": unit["cash"] + unit["bank"]}])  # fmt: skip

	left, _rate, cooked = unit["rice"]
	items = ["Rice", *[c for c, *_r in STOCK_ITEMS if c != "Rice"], *[c for c, _a in MORE_ITEMS]]
	weekly = {item: cooked if item == "Rice" else 2 + (i + number) % 4 for i, item in enumerate(items)}
	# rice: four weeks of cooking each month, and what should remain is bought in October
	quantity = lambda item, month: (4 * cooked + (left if month == 0 else 0)) if item == "Rice" else 4 * weekly[item] + 3 + number  # noqa: E731

	def bill(date, supplier, rows, pay, draft=False):
		total = sum(r["qty"] * r["rate"] for r in rows)
		values = dict(doctype="Purchase Invoice", company=company, supplier=supplier, posting_date=date, set_posting_time=1, bill_date=date,
			due_date=add_days(date, 30), buying_price_list=price_list, update_stock=1 if rows[0]["item_code"] in PRICE else 0, items=rows)  # fmt: skip
		if values["update_stock"]:
			values["set_warehouse"] = store
		if pay:
			values.update(is_paid=1, mode_of_payment=pay[0], cash_bank_account=pay[1], paid_amount=total)
		return insert(not draft, **values)

	def row(item, qty, rate):
		return {"item_code": item, "qty": qty, "rate": rate, "cost_center": f"Kitchen - {abbr}", **({"warehouse": store} if item in PRICE else {})}

	for month, (_name, prefix) in enumerate(MONTHS):
		for n in range(8):
			supplier = SUPPLIERS[(n + month + number) % len(SUPPLIERS)]
			# all stock arrives before the first cooking day of the month
			date = f"{prefix}-{1 if n < 4 else 2 if n < 7 else 20:02d}"
			if n < 7:
				rows = [row(item, quantity(item, month), rate_of(item, month, number)) for item in items[n::7]]
			else:
				rows = [row("Vegetables", 1, 4_200 + number * 300), row("Milk", 1, 2_600 + number * 200), row("Fuel", 1, 3_100 + number * 100)]
			# thirds: paid in cash, paid from the bank, on credit
			pay = (("Cash", cash), ("Wire Transfer", bank), None)[n % 3]
			invoice = bill(date, supplier, rows, pay)
			if not pay and month < 2 and n == 2:  # one credit bill a month is settled; the others stay owed
				settle(invoice, bank, date)
	for supplier in SUPPLIERS[:2]:
		bill("2026-12-30", supplier, [row("Sugar", 5, 46)], None, draft=True)
	for item in items:
		name = frappe.db.get_value("Item Price", {"item_code": item, "price_list": price_list})
		price = frappe.get_doc("Item Price", name) if name else frappe.get_doc({"doctype": "Item Price", "item_code": item, "price_list": price_list})
		price.price_list_rate = rate_of(item, 2, number)
		price.save()

	def voucher(kind, date, mode, head, amount, narration, submit=True):
		return insert(submit, doctype="Cash Bank Voucher", company=company, voucher_type=kind, posting_date=date, mode=mode,
			bank_account=bank_account if mode == "Bank" else None, account_head=f"{head} - {abbr}", amount=amount, narration=f"UAT {narration}")  # fmt: skip

	for _name, prefix in MONTHS:
		voucher("Receipt", f"{prefix}-05", "Bank", "Govt. grant received", unit["students"] * 850, "monthly grant")
		voucher("Receipt", f"{prefix}-06", "Cash", "Zohra trust", 25_000 + number * 5_000, "loan from the trust")
		voucher("Payment", f"{prefix}-07", "Bank", "Salaries", 32_000 + number * 2_000, "salaries")
		voucher("Payment", f"{prefix}-08", "Cash", "GESCOM", 2_400 + number * 100, "electricity bill")
		voucher("Payment", f"{prefix}-09", "Cash", "Education", 1_800 + number * 100, "school books")
	voucher("Payment", "2026-12-29", "Cash", "Miscellaneous", 750, "draft to submit", submit=False)

	for month, (_name, prefix) in enumerate(MONTHS):
		for week, day in enumerate((3, 10, 17, 24)):
			insert(True, doctype="Material Consumption", company=company, posting_date=f"{prefix}-{day:02d}",
				items=[{"item_code": item, "qty": weekly[item]} for item in (items if week % 2 == 0 else items[:8])])  # fmt: skip
	insert(doctype="Material Consumption", company=company, posting_date="2026-12-28", items=[{"item_code": "Rice", "qty": 2}])
	insert(True, doctype="Stock Entry", stock_entry_type="Material Transfer", company=company, posting_date="2026-12-26", set_posting_time=1,
		items=[{"item_code": "Sugar", "qty": 4, "s_warehouse": store, "t_warehouse": f"Kitchen Pantry - {abbr}"}])  # fmt: skip

	for month, (name, _prefix) in enumerate(MONTHS[:2]):
		statement = frappe.get_doc({"doctype": "Food Expenditure Statement", "company": company, "month": name, "year": 2026, "is_opening": int(month == 0)})
		statement.run_method("fill")
		statement.insert()
		statement.submit()


def settle(invoice, bank, date):
	from erpnext.accounts.doctype.payment_entry.payment_entry import get_payment_entry

	entry = get_payment_entry("Purchase Invoice", invoice.name)
	entry.update({"mode_of_payment": "Wire Transfer", "paid_from": bank, "posting_date": add_days(date, 5), "reference_no": f"UAT-{invoice.name}", "reference_date": add_days(date, 5)})
	entry.insert()
	entry.submit()


def residents(company, unit):
	abbr = unit["abbr"]
	first = ("Aisha", "Bushra", "Chandni", "Dilnaz", "Eram", "Farha", "Gulnar", "Hiba", "Iqra", "Juveria", "Kulsum", "Lubna", "Mehar", "Nida")
	for n in range(1, unit["students"] + 1):
		enrollment = make_student(company, n, trust_class=f"Class {6 + n % 5}")
		name = f"UAT {first[n % len(first)]} {abbr}{n:02d}"
		frappe.db.set_value("Trust Student", enrollment.student, "student_name", name)
		frappe.db.set_value("Student Enrollment", enrollment.name, {"student_name": name, "school": SCHOOLS[n % 2]})
	for job, title in (("Warden", "House Mother"), ("Cook", "Cook"), ("Helper", "Asst Cook")):
		master_data.add_staff(company, f"UAT {job} {abbr}", title, "PUC")

	for name in ("October", "November", "December"):
		sheet = make_attendance(company, name, working_days=(24, 23))
		sheet.run_method("fill_rows")
		sheet.insert()
		if name != "December":
			sheet.submit()

	results = frappe.get_doc({"doctype": "Result Sheet of Inmates", "company": company, "academic_year": "2026-27", "exam": "Mid-term", "exam_date": "2026-10-20"})
	results.run_method("fill_rows")
	for i, line in enumerate(results.rows):
		passed = i % 9 != 8
		line.marks_obtained = int(line.max_marks * (0.55 + (i % 7) * 0.05 if passed else 0.25))
		line.result = "Pass" if passed else "Fail"
	results.insert()
	results.submit()


def users(password_file):
	lines = []
	for email, (name, roles) in USERS.items():
		if not frappe.db.exists("User", email):
			insert(doctype="User", email=email, first_name=f"UAT {name}", send_welcome_email=0, roles=[{"role": role} for role in roles])
			password = frappe.generate_hash(length=16)
			update_password(email, password)
			lines.append(f"{email}  {password}\n")
	if lines:
		with os.fdopen(os.open(password_file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as handle:
			handle.writelines(lines)
		print(f"Passwords written to {password_file}")


def expected():
	"""Read the figures the guide quotes back from the ledgers."""
	only_here()
	one = lambda sql, *values: frappe.db.sql(sql, values)[0][0]  # noqa: E731
	for company, unit in UNITS.items():
		abbr = unit["abbr"]
		balance = lambda account: flt(one("select sum(debit-credit) from `tabGL Entry` where is_cancelled=0 and account=%s", account), 2)  # noqa: E731
		qty = lambda item, store: flt(one("select sum(actual_qty) from tabBin where item_code=%s and warehouse=%s", item, f"{store} - {abbr}"))  # noqa: E731
		print(f"\n{company} ({abbr})")
		print("  cash", balance(f"Cash - {abbr}"), " bank", balance(f"Bank - {abbr}"), " owed to suppliers", -balance(f"Creditors - {abbr}"))
		print("  Rice kg", qty("Rice", "Hostel Store"), " Rice list rate", frappe.db.get_value("Item Price", {"item_code": "Rice", "price_list": f"UAT Buying {abbr}"}, "price_list_rate"))
		print("  Sugar kg store", qty("Sugar", "Hostel Store"), " pantry", qty("Sugar", "Kitchen Pantry"), " Daal kg", qty("Daal", "Hostel Store"))
		for label, doctype, filters in (
			("invoices submitted", "Purchase Invoice", {"docstatus": 1}), ("invoices draft", "Purchase Invoice", {"docstatus": 0}),
			("invoices unpaid", "Purchase Invoice", {"docstatus": 1, "outstanding_amount": [">", 0]}), ("payment entries", "Payment Entry", {"docstatus": 1}),
			("vouchers submitted", "Cash Bank Voucher", {"docstatus": 1}), ("consumption submitted", "Material Consumption", {"docstatus": 1}),
			("statements", "Food Expenditure Statement", {"docstatus": 1}), ("attendance submitted", "Boarding Attendance", {"docstatus": 1}),
		):  # fmt: skip
			print(f"  {label}: {frappe.db.count(doctype, {'company': company, **filters})}")
		print("  students", frappe.db.count("Student Enrollment", {"unit": company}))
		for name, total in frappe.db.sql("select name, total_expenditure from `tabFood Expenditure Statement` where company=%s and docstatus=1 order by period_start", company):
			print("  food expenditure", name, total)
	print("\nshared items", frappe.db.count("Item", {"custom_on_food_statement": 1}), "suppliers", frappe.db.count("Supplier"))
