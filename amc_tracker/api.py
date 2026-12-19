# Copyright (c) 2026, Dux Digitech and contributors
# For license information, please see license.txt

"""Server side of the AMC Tracker page (/app/amc_tracker).

Every method returns {"ok": True, ..., "boot": <fresh data>} or {"ok": False, "msg": "..."}.
The checks that matter (dates, links, permissions, submit rules) live in the DocType controllers,
so the page and the desk forms follow the same rules.
"""

import functools
import json

import frappe
from frappe import _
from frappe.utils import getdate, now, nowdate, strip_html_tags

from amc_tracker import logic
from amc_tracker.amc_tracker.doctype.amc_contract import amc_contract as contract_mod

ASSET, CONTRACT, VISIT = "AMC Asset", "AMC Contract", "AMC Visit"
VENDOR = "AMC Vendor"
CONTRACT_ASSET = "AMC Contract Asset"
ASSET_TYPE = "AMC Asset Type"
KIND = {
	"asset": ASSET,
	"contract": CONTRACT,
	"visit": VISIT,
	"vendor": VENDOR,
	"assettype": ASSET_TYPE,
}
# kind -> (child table ka fieldname, uske fields)
CHILD_TABLE = {"contract": ("assets", ("asset",))}
STATUSES = ("Not started", "Quotation requested", "Quotation received", "WO issued", "Renewed", "Not renewing")
AO_ROLE = "Admin Office AO"
VISIT_APPROVAL = ("Pending approval", "Approved", "Rejected")


def _can_approve():
	"""Only the Admin Office AO approves. System Manager is kept so the site is never locked out."""
	roles = set(frappe.get_roles())
	return AO_ROLE in roles or "System Manager" in roles


def guarded(fn):
	"""Turn a validation or permission error into {"ok": False, "msg": ...} and undo the half-done work."""

	@functools.wraps(fn)
	def wrapper(*args, **kwargs):
		try:
			return fn(*args, **kwargs)
		except (frappe.ValidationError, frappe.PermissionError) as e:
			frappe.db.rollback()
			frappe.clear_messages()
			return {"ok": False, "msg": strip_html_tags(str(e)) or _("Not allowed.")}

	return wrapper


def _perm(doctype):
	letters = ""
	for letter, ptype in (("r", "read"), ("c", "create"), ("u", "write"), ("d", "delete")):
		if frappe.has_permission(doctype, ptype):
			letters += letter
	if frappe.get_meta(doctype).is_submittable:
		if frappe.has_permission(doctype, "submit"):
			letters += "s"
		if frappe.has_permission(doctype, "cancel"):
			letters += "x"
	return letters


def _writable(doctype):
	meta = frappe.get_meta(doctype)
	return {df.fieldname for df in meta.fields if df.fieldtype not in frappe.model.no_value_fields and not df.read_only}


def _after_submit_fields():
	return {df.fieldname for df in frappe.get_meta(CONTRACT).fields if df.allow_on_submit}


def _safe(fn, default):
	"""Optional lists (work orders, purchase documents) are left empty when the user may not read them."""
	try:
		return fn()
	except frappe.PermissionError:
		frappe.clear_messages()
		return default


def _campuses():
	"""Campus dropdown.

	ERPNext ki poori Company list nahi: sirf wo company jo AMC Tracker me pehle se chal rahi hai.
	frappe.get_all permission nahi dekhta, isliye jis user ko Company padhne ka haq nahi
	(jaise Admin Office AO) uske liye bhi list khaali nahi hoti.
	"""
	used = set()
	for dt, fld in ((ASSET, "campus"), (CONTRACT_ASSET, "campus")):
		try:
			used.update(frappe.get_all(dt, pluck=fld, distinct=True, limit_page_length=0) or [])
		except Exception:
			pass
	names = sorted(n for n in used if n)
	if names:
		return names
	# naye server par abhi koi asset nahi hai -> pehla chunne ke liye saari company do
	return frappe.get_all("Company", pluck="name", order_by="name asc", limit_page_length=0)


def _masters():
	return {
		"asset_types": _safe(
			lambda: frappe.get_list(
				"AMC Asset Type", filters={"disabled": 0}, pluck="name", order_by="name asc", limit_page_length=0
			),
			[],
		),
		"asset_type_rows": _safe(
			lambda: frappe.get_list(
				"AMC Asset Type",
				fields=["name", "id_prefix", "disabled", "description"],
				order_by="name asc",
				limit_page_length=0,
			),
			[],
		),
		"companies": _safe(_campuses, []),
		"suppliers": _safe(
			lambda: frappe.get_list("Supplier", filters={"disabled": 0}, pluck="name", order_by="name asc", limit_page_length=0), []
		),
		"vendors": _safe(
			lambda: frappe.get_list(VENDOR, filters={"disabled": 0}, pluck="name", order_by="name asc", limit_page_length=0), []
		),
	}


def _boot():
	assets = frappe.get_list(ASSET, fields=["*"], order_by="name asc", limit_page_length=0)
	contracts = frappe.get_list(CONTRACT, fields=["*"], filters={"docstatus": ["<", 2]}, order_by="name asc", limit_page_length=0)
	visits = frappe.get_list(VISIT, fields=["*"], order_by="planned_date asc", limit_page_length=0)
	vendors = _safe(lambda: frappe.get_list(VENDOR, fields=["*"], order_by="vendor_name asc", limit_page_length=0), [])
	for v in vendors:
		v["id"] = v.name

	names = [c.name for c in contracts]
	rows = {}
	if names:
		for r in frappe.get_all(
			"AMC Contract Asset", filters={"parent": ["in", names], "parenttype": CONTRACT}, fields=["parent", "asset"], order_by="idx asc"
		):
			rows.setdefault(r.parent, []).append({"asset": r.asset})

	visible = {ASSET: {a.name for a in assets}, CONTRACT: set(names)}
	files = {}
	for f in frappe.get_all(
		"File",
		filters={"attached_to_doctype": ["in", [ASSET, CONTRACT]], "is_folder": 0},
		fields=["name", "file_name", "file_url", "attached_to_doctype", "attached_to_name", "is_private"],
		order_by="creation asc",
	):
		if f.attached_to_name in visible.get(f.attached_to_doctype, ()):
			files.setdefault((f.attached_to_doctype, f.attached_to_name), []).append(
				{"name": f.name, "file_name": f.file_name, "file_url": f.file_url, "is_private": f.is_private}
			)

	out_assets, out_contracts = [], []
	for a in assets:
		a["id"] = a.name
		a["files"] = files.get((ASSET, a.name), [])
		out_assets.append(a)
	for c in contracts:
		c["id"] = c.name
		c["assets"] = rows.get(c.name, [])
		c["files"] = files.get((CONTRACT, c.name), [])
		out_contracts.append(c)
	for v in visits:
		v["id"] = v.name

	return {
		"ok": True,
		"today": str(getdate(nowdate())),
		"user": {"name": frappe.session.user, "full_name": frappe.db.get_value("User", frappe.session.user, "full_name")},
		"perms": {k: _perm(dt) for k, dt in KIND.items()},
		"after_submit": sorted(_after_submit_fields()),
		"can_approve": _can_approve(),
		"visit_approval": list(VISIT_APPROVAL),
		"series": logic.ASSET_TYPE_PREFIX,
		"default_prefix": logic.DEFAULT_PREFIX,
		"expiring_days": logic.EXPIRING_DAYS,
		"warranty_days": logic.WARRANTY_DAYS,
		"masters": _masters(),
		"assets": out_assets,
		"contracts": out_contracts,
		"visits": visits,
		"vendors": vendors,
		"asset_types": _asset_type_rows(),
		"work": _work(out_assets),
	}


def _work(assets):
	"""Asset page "Work done": submitted ERP Purchase Orders that tag these assets.

	If anything fails the page still loads; Work done is just left empty.
	"""
	try:
		from amc_tracker import erp_link

		return erp_link.work_rows([a.name for a in assets])
	except Exception:
		frappe.log_error(title="AMC Tracker: Work done rows")
		return []


def _asset_type_rows():
	rows = _safe(lambda: frappe.get_list(ASSET_TYPE, fields=["*"], order_by="name asc", limit_page_length=0), [])
	for r in rows:
		r["id"] = r.name
	return rows




@frappe.whitelist()
@guarded
def bootstrap():
	return _boot()


def _clean_rows(rows, fields):
	out = []
	for r in rows or []:
		if not isinstance(r, dict):
			r = {fields[0]: r}
		row = {k: (None if r.get(k) in ("", None) else r.get(k)) for k in fields}
		if any(row.get(k) is not None for k in fields):
			out.append(row)
	return out


def _save(kind, data):
	doctype = KIND[kind]
	data = json.loads(data) if isinstance(data, str) else dict(data or {})
	name = data.get("name") or data.get("id")
	values = {k: (None if v == "" else v) for k, v in data.items() if k in _writable(doctype)}
	table, tfields = CHILD_TABLE.get(kind, (None, None))
	rows = _clean_rows(data.get(table), tfields) if table and table in data else None
	if name:
		doc = frappe.get_doc(doctype, name)
		doc.check_permission("write")
		if kind == "contract" and doc.docstatus == 1:
			# a submitted contract can only change the fields that allow it
			values = {k: v for k, v in values.items() if k in _after_submit_fields()}
			rows = None
		doc.update(values)
		if rows is not None and table:
			doc.set(table, [])
			for r in rows:
				doc.append(table, r)
		doc.save()
	else:
		doc = frappe.new_doc(doctype)
		doc.update(values)
		for r in rows or []:
			doc.append(table, r)
		doc.insert()
	return doc


@frappe.whitelist()
@guarded
def save_record(kind, data):
	doc = _save(kind, data)
	return {"ok": True, "name": doc.name, "boot": _boot()}


@frappe.whitelist()
@guarded
def delete_record(kind, name):
	frappe.delete_doc(KIND[kind], name)
	return {"ok": True, "boot": _boot()}


@frappe.whitelist()
@guarded
def generate_schedule(name):
	result = contract_mod.build_schedule(name)
	return dict(result, ok=True, boot=_boot())


@frappe.whitelist()
@guarded
def create_renewal(name):
	return {"ok": True, "name": contract_mod.build_renewal(name), "boot": _boot()}


@frappe.whitelist()
@guarded
def submit_contract(name):
	doc = frappe.get_doc(CONTRACT, name)
	doc.check_permission("submit")
	doc.submit()
	return {"ok": True, "name": doc.name, "boot": _boot()}


@frappe.whitelist()
@guarded
def submit_record(kind, name):
	doc = frappe.get_doc(KIND[kind], name)
	doc.check_permission("submit")
	doc.submit()
	return {"ok": True, "name": doc.name, "boot": _boot()}


@frappe.whitelist()
@guarded
def cancel_record(kind, name):
	doc = frappe.get_doc(KIND[kind], name)
	doc.check_permission("cancel")
	doc.cancel()
	return {"ok": True, "name": doc.name, "boot": _boot()}


@frappe.whitelist()
@guarded
def cancel_contract(name):
	doc = frappe.get_doc(CONTRACT, name)
	doc.check_permission("cancel")
	doc.cancel()
	return {"ok": True, "name": doc.name, "boot": _boot()}


@frappe.whitelist()
@guarded
def set_visit_approval(name, status, remarks=None):
	if status not in VISIT_APPROVAL:
		frappe.throw(_("Unknown approval status."))
	if status != "Pending approval" and not _can_approve():
		frappe.throw(_("Only the Admin Office AO can approve or reject a service visit."))
	remarks = (remarks or "").strip()
	if status == "Rejected" and not remarks:
		frappe.throw(_("Please write why this visit is being rejected."))
	doc = frappe.get_doc(VISIT, name)
	doc.check_permission("write")
	if status == "Approved" and not doc.done_date:
		frappe.throw(_("Fill the Done date before approving this visit."))
	doc.approval_status = status
	doc.approved_by = frappe.session.user if status != "Pending approval" else None
	doc.approved_on = now() if status != "Pending approval" else None
	if remarks:
		doc.approval_remarks = remarks
	doc.save()
	return {"ok": True, "boot": _boot()}


@frappe.whitelist()
@guarded
def set_renewal_status(name, status):
	if status not in STATUSES:
		frappe.throw(_("Unknown renewal status."))
	doc = frappe.get_doc(CONTRACT, name)
	doc.check_permission("write")
	# approved contract ka koi field form se nahi badalta; renewal status sirf is button se
	frappe.db.set_value(CONTRACT, name, "renewal_status", status, update_modified=False)
	return {"ok": True, "boot": _boot()}


@frappe.whitelist()
@guarded
def remove_file(name):
	f = frappe.get_doc("File", name)
	if f.attached_to_doctype not in (ASSET, CONTRACT) or not f.attached_to_name:
		frappe.throw(_("This file does not belong to AMC Tracker."))
	if not frappe.has_permission(f.attached_to_doctype, "write", doc=f.attached_to_name):
		frappe.throw(_("You cannot change this record."))
	frappe.delete_doc("File", name, ignore_permissions=True)
	return {"ok": True, "boot": _boot()}


@frappe.whitelist()
@guarded
def link_info(doctype, name):
	"""Values the form copies from an AMC Work Order."""
	fields = {
	}
	if doctype not in fields:
		frappe.throw(_("Not allowed."))
	if not frappe.has_permission(doctype, "read", doc=name):
		frappe.throw(_("You cannot read {0}.").format(name))
	info = frappe.db.get_value(doctype, name, fields[doctype], as_dict=True)
	if not info:
		frappe.throw(_("{0} was not found.").format(name))
	return {"ok": True, "info": info}
