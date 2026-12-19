# Copyright (c) 2026, Dux Digitech and contributors
# For license information, please see license.txt

import frappe

# "Maintenance User" is the standard ERPNext role and already exists.
ROLES = ("AMC Manager", "Campus Viewer", "Admin Office AO")


def before_install():
	ensure_roles()


def after_install():
	ensure_roles()
	ensure_asset_types()


def ensure_asset_types():
	"""Asset type master ko pehli baar bhar do. Dobara chalane par kuch nahi badlega."""
	from amc_tracker import logic

	for type_name, prefix in logic.ASSET_TYPE_PREFIX.items():
		if not frappe.db.exists("AMC Asset Type", type_name):
			frappe.get_doc(
				{"doctype": "AMC Asset Type", "type_name": type_name, "id_prefix": prefix}
			).insert(ignore_permissions=True)
	for type_name in ("Lab Equipment", "Other"):
		if not frappe.db.exists("AMC Asset Type", type_name):
			frappe.get_doc(
				{"doctype": "AMC Asset Type", "type_name": type_name, "id_prefix": logic.DEFAULT_PREFIX}
			).insert(ignore_permissions=True)


def ensure_roles():
	"""Roles are created before the doctypes that use them are synced. Safe to run again."""
	for role in ROLES:
		if not frappe.db.exists("Role", role):
			frappe.get_doc({"doctype": "Role", "role_name": role, "desk_access": 1}).insert(ignore_permissions=True)
	if not frappe.db.exists("Role", "Maintenance User"):
		frappe.get_doc({"doctype": "Role", "role_name": "Maintenance User", "desk_access": 1}).insert(ignore_permissions=True)
