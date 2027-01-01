"""The company a login session works in. Held on the server, never taken from the browser (spec 11).

`current()` answers for this request or job:
  None              no restriction: scripts, migrations and jobs that carry no company
  company is None   an interactive request with no usable selection: nothing owned may be seen
  company set       only that company. mode "setup" is a System Manager preparing a company
                    that is not a ready unit: configuration records only
"""

import hashlib
import json
from collections import namedtuple
from contextlib import contextmanager
from urllib.parse import unquote

import frappe
import frappe.permissions
from frappe import _
from redis.exceptions import WatchError

from zohra_trust.utils.units import candidates, eligible_units, is_eligible, is_under, root_company

HEADER = "X-Zohra-Company"
REVISION_HEADER = "X-Zohra-Revision"
Context = namedtuple("Context", "company mode revision", defaults=(None,))
NOTHING = Context(None, None)


class CompanyChanged(frappe.ValidationError):
	http_status_code = 409


def request():
	return getattr(frappe.local, "request", None)


def interactive():
	"""A browser login. Token and script callers have their user name as the session id."""
	user, sid = frappe.session.user, frappe.session.sid
	return bool(request()) and user != "Guest" and bool(sid) and sid != user


def header(name=HEADER):
	return unquote(request().headers.get(name) or "") if request() else ""


def _key():
	# the session id is a credential: only its hash is kept. make_key adds the site.
	return frappe.cache.make_key(f"zohra_company|{hashlib.sha256(frappe.session.sid.encode()).hexdigest()}")


def _ttl():
	from frappe.sessions import get_expiry_in_seconds

	return get_expiry_in_seconds()


def stored():
	"""{"user", "company", "revision"} of this session, or None. Shared by every worker through redis."""
	raw = frappe.cache.get(_key())
	value = raw and json.loads(raw)
	if not value or value["user"] != frappe.session.user:
		return None
	frappe.cache.expire(_key(), _ttl())
	return value


def permitted(company, user=None):
	"""The user's own User Permissions on Company stay in force, read as Frappe reads them.

	A restriction that applies only to some other DocType does not limit which company can be worked in.
	"""
	rules = frappe.permissions.get_user_permissions(user or frappe.session.user).get("Company", [])
	allowed = frappe.permissions.get_allowed_docs_for_doctype(rules, "Company")
	return not allowed or company in allowed


def may_set_up(company):
	"""A System Manager prepares a unit: a company that could become one, never a group or an outsider."""
	return (
		"System Manager" in frappe.get_roles()
		and frappe.db.get_value("Company", company, "is_group") == 0
		and (not root_company() or is_under(company, root_company()))
	)


def allowed_mode(company):
	"""How this user may work in a company: "work", "setup" or None. Asked again on every request."""
	if not company or not permitted(company):
		return None
	if is_eligible(company):
		return "work"
	return "setup" if may_set_up(company) else None


def setup_companies():
	"""Units not ready yet that this user may set up."""
	if "System Manager" not in frappe.get_roles():
		return []
	root = root_company()
	names = candidates(root) if root else frappe.get_all("Company", filters={"is_group": 0}, pluck="name", order_by="name asc")
	ready = set(eligible_units())
	return [n for n in names if n not in ready and permitted(n)]


def _resolve():
	if interactive():
		value = stored() or {}
		company, revision = value.get("company"), value.get("revision")
		mode = allowed_mode(company)
	elif frappe.session.user != "Guest":
		# an integration has no session: it names its company on every call
		company, revision = header(), None
		mode = "work" if company and allowed_mode(company) == "work" else None
	else:
		company = mode = revision = None
	return Context(company, mode, revision) if mode else NOTHING


def current():
	if company := frappe.flags.zohra_company:
		return Context(company, "work")
	if not request():
		return None
	# read once per request, so a switch in another tab cannot change the company half way through
	memo = getattr(frappe.local, "zohra_context", None)
	if not memo or memo[0] is not request() or memo[1] != (frappe.session.user, frappe.session.sid):
		frappe.local.zohra_context = (request(), (frappe.session.user, frappe.session.sid), _resolve())
	return frappe.local.zohra_context[2]


def changed():
	frappe.throw(
		_("The company was changed in another tab or window. Nothing was saved. Switch back to continue with this screen."),
		CompanyChanged,
		title=_("Company Changed"),
	)


def switch(company, revision=None):
	"""Select a company for this session, if `revision` is still the one the caller saw."""
	if not interactive():
		frappe.throw(_("A company is selected from a login session"), frappe.PermissionError)
	company = frappe.db.get_value("Company", company, "name")
	mode = allowed_mode(company)
	if not mode:
		frappe.throw(_("This company cannot be worked in"), frappe.PermissionError)
	new = {"user": frappe.session.user, "company": company, "revision": frappe.generate_hash(length=12)}
	with frappe.cache.pipeline() as pipe:
		try:
			pipe.watch(_key())
			raw = pipe.get(_key())
			old = json.loads(raw) if raw else {}
			if old.get("revision", "") != (revision or ""):
				changed()
			pipe.multi()
			pipe.set(_key(), json.dumps(new), ex=_ttl())
			pipe.execute()
		except WatchError:
			changed()
	frappe.local.zohra_context = None
	return {"company": company, "revision": new["revision"], "mode": mode}


def forget(login_manager=None):
	"""on_logout hook."""
	if frappe.session.sid:
		frappe.cache.delete(_key())


@contextmanager
def company_context(company):
	"""For jobs and scripts: work in exactly one company, whatever any browser is doing."""
	if frappe.db.get_value("Company", company, "is_group") != 0:
		frappe.throw(_("{0} is not a company that can be worked in").format(company))
	previous = frappe.flags.zohra_company
	frappe.flags.zohra_company = company
	try:
		yield
	finally:
		frappe.flags.zohra_company = previous


def run_for_company(job, company, actor, **kwargs):
	"""Job entry point. Company and user travel inside the job, so nothing can lose or replace them.

	Both are checked again when the job runs: a job that may no longer run fails, it never runs unscoped.
	"""
	if not frappe.db.get_value("User", actor, "enabled"):
		frappe.throw(_("The job for {0} can no longer run").format(company), frappe.PermissionError)
	previous = frappe.session.user
	if actor != previous:
		frappe.set_user(actor)
	try:
		if allowed_mode(company) != "work":
			frappe.throw(_("{0} may no longer work in {1}").format(actor, company), frappe.PermissionError)
		with company_context(company):
			return frappe.get_attr(job)(**kwargs)
	finally:
		if actor != previous:
			frappe.set_user(previous)
