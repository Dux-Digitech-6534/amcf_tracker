# Copyright (c) 2026, Dux Digitech and contributors
# For license information, please see license.txt

"""ERP link: Purchase Order <-> AMC Asset.

- Purchase Order gets an "Asset (Repair / Service)" section: a "Choose Asset" button + the "AMC PO Asset" table.
- Choose Asset dialog data: only assets of the PO's Company (AMC Asset.campus = PO.company).
- AMC Tracker asset page "Work done": submitted Purchase Orders that tag the asset, with their invoices.

No asset is bought here; the PO only records which asset the repair / service work was for.
"""

import frappe
from frappe import _
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
from frappe.utils import flt

PO = "Purchase Order"
ASSET = "AMC Asset"
LINK_DT = "AMC PO Asset"
TABLE_FIELD = "amc_assets"
# the new section goes after the PO's top block; the first of these fields found on the site is the anchor
ANCHORS = ("custom_po_remark_", "source_type", "supplier_warehouse", "company")


def setup():
	"""Sync the child doctype and create the Purchase Order fields. Safe to run again.

	Runs after_migrate; the first time:  bench --site <site> execute amc_tracker.erp_link.setup
	"""
	frappe.reload_doc("amc_tracker", "doctype", "amc_po_asset")
	meta = frappe.get_meta(PO)
	anchor = next((f for f in ANCHORS if meta.has_field(f)), "company")
	create_custom_fields(
		{
			PO: [
				{
					"fieldname": "amc_asset_section",
					"fieldtype": "Section Break",
					"label": "Asset (Repair / Service)",
					"insert_after": anchor,
				},
				{
					"fieldname": "amc_choose_asset",
					"fieldtype": "Button",
					"label": "Choose Asset",
					"insert_after": "amc_asset_section",
					"allow_on_submit": 1,
					"description": "Which asset is this repair / service PO for? Only assets of the PO's Company are shown.",
				},
				{
					"fieldname": TABLE_FIELD,
					"fieldtype": "Table",
					"label": "Assets",
					"options": LINK_DT,
					"insert_after": "amc_choose_asset",
					"allow_on_submit": 1,
				},
			]
		},
		# skip re-validating the whole Purchase Order doctype: a site's own PO setup (for example a
		# naming_series default missing from its options) must not stop these three fields
		ignore_validate=True,
		update=True,
	)
	frappe.clear_cache(doctype=PO)


def _check_po_access(company):
	if not company:
		frappe.throw(_("Please select a Company first, then click Choose Asset."))
	if not (frappe.has_permission(PO, "create") or frappe.has_permission(PO, "write")):
		frappe.throw(_("You do not have permission to create Purchase Orders."), frappe.PermissionError)
	from frappe.core.doctype.user_permission.user_permission import get_user_permissions

	allowed = {d.get("doc") for d in (get_user_permissions().get("Company") or [])}
	if allowed and company not in allowed:
		frappe.throw(_("You do not have access to company {0}.").format(company), frappe.PermissionError)


@frappe.whitelist()
def picker_data(company):
	"""Choose Asset dialog: every asset of this company (Retired too; the dialog hides them by default).

	Purchase users usually cannot read AMC Asset, so get_all returns only the fields the dialog needs,
	after checking above that the user may create a PO and may access this company.
	"""
	_check_po_access(company)
	assets = frappe.get_all(
		ASSET,
		filters={"campus": company},
		fields=[
			"name",
			"asset_name",
			"asset_type",
			"asset_type_other",
			"capacity",
			"make",
			"model",
			"serial_no",
			"site_building",
			"exact_location",
			"asset_status",
			"amc_status",
		],
		order_by="asset_type asc, name asc",
		limit_page_length=0,
	)
	types = frappe.get_all(
		"AMC Asset Type", filters={"disabled": 0}, fields=["name", "id_prefix"], order_by="name asc", limit_page_length=0
	)
	return {"company": company, "types": types, "assets": assets}


def validate_po_assets(doc, method=None):
	"""PO save / submit / update after submit: every asset belongs to the PO's company, and none is tagged twice."""
	rows = [r for r in (doc.get(TABLE_FIELD) or []) if r.asset]
	if not rows:
		return
	campus = dict(
		frappe.get_all(ASSET, filters={"name": ["in", [r.asset for r in rows]]}, fields=["name", "campus"], as_list=True)
	)
	seen = set()
	for r in rows:
		if r.asset in seen:
			frappe.throw(_("Assets row {0}: asset {1} is tagged more than once.").format(r.idx, r.asset))
		seen.add(r.asset)
		if r.asset not in campus:
			frappe.throw(_("Assets row {0}: asset {1} was not found.").format(r.idx, r.asset))
		if doc.company and campus[r.asset] and campus[r.asset] != doc.company:
			frappe.throw(
				_("Assets row {0}: asset {1} belongs to company {2}, but this PO is for {3}.").format(
					r.idx, r.asset, campus[r.asset], doc.company
				)
			)


def work_rows(asset_names=None):
	"""AMC Tracker asset page "Work done": one row per (asset, submitted PO), with its invoices.

	asset_names: only rows for these assets (the ones the page shows). None = all.
	Amount is the PO's base_grand_total; when a PO tags N assets the page shows each asset's share as total / N.
	"""
	if not frappe.db.table_exists(LINK_DT):
		return []
	params = {}
	cond = ""
	if asset_names is not None:
		if not asset_names:
			return []
		cond = " and l.asset in %(assets)s"
		params["assets"] = tuple(asset_names)
	rows = frappe.db.sql(
		f"""
		select l.asset, po.name as po, po.transaction_date as date, po.supplier, po.supplier_name,
			po.company, po.base_grand_total as po_total, po.per_billed, po.status
		from `tabAMC PO Asset` l
		inner join `tabPurchase Order` po on po.name = l.parent
		where l.parenttype = 'Purchase Order' and l.parentfield = 'amc_assets' and po.docstatus = 1{cond}
		order by po.transaction_date desc, po.name desc
		""",
		params,
		as_dict=True,
	)
	if not rows:
		return []
	pos = tuple(sorted({r.po for r in rows}))
	counts = dict(
		frappe.db.sql(
			"""select parent, count(distinct asset) from `tabAMC PO Asset`
			where parenttype = 'Purchase Order' and parentfield = 'amc_assets' and parent in %(pos)s group by parent""",
			{"pos": pos},
		)
	)
	work = dict(
		frappe.db.sql(
			"""select parent, group_concat(item_name order by idx separator ', ') from `tabPurchase Order Item`
			where parent in %(pos)s group by parent""",
			{"pos": pos},
		)
	)
	invoices = {}
	for i in frappe.db.sql(
		"""select pii.purchase_order as po, pi.name, pi.posting_date, pi.bill_no
		from `tabPurchase Invoice Item` pii
		inner join `tabPurchase Invoice` pi on pi.name = pii.parent
		where pi.docstatus = 1 and pii.purchase_order in %(pos)s
		group by pii.purchase_order, pi.name, pi.posting_date, pi.bill_no
		order by pi.posting_date asc, pi.name asc""",
		{"pos": pos},
		as_dict=True,
	):
		invoices.setdefault(i.po, []).append(
			{"name": i.name, "date": str(i.posting_date) if i.posting_date else "", "bill_no": i.bill_no}
		)

	out = []
	for r in rows:
		total = flt(r.po_total, 2)
		billed = min(flt(r.per_billed), 100.0)
		out.append(
			{
				"asset": r.asset,
				"po": r.po,
				"date": str(r.date) if r.date else "",
				"supplier": r.supplier_name or r.supplier,
				"company": r.company,
				"status": r.status,
				"work": work.get(r.po) or "",
				"po_total": total,
				"per_billed": flt(r.per_billed, 2),
				"invoiced": flt(total * billed / 100, 2),
				"n_assets": counts.get(r.po) or 1,
				"invoices": invoices.get(r.po, []),
			}
		)
	return out
