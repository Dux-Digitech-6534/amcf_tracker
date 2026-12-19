# Copyright (c) 2026, Dux Digitech and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document


class AMCAssetType(Document):
	def validate(self):
		self.type_name = (self.type_name or "").strip()
		self.id_prefix = (self.id_prefix or "").strip().upper()
		if not self.id_prefix.replace("-", "").isalnum():
			frappe.throw(_("The ID prefix can only hold letters, numbers and a dash."))

	def on_trash(self):
		used = frappe.db.count("AMC Asset", {"asset_type": self.name})
		if used:
			frappe.throw(_("{0} assets still use this type, so it cannot be deleted.").format(used))
