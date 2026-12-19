// Copyright (c) 2026, Dux Digitech and contributors
// For license information, please see license.txt

const AMC_CONTRACT = "amc_tracker.amc_tracker.doctype.amc_contract.amc_contract.";

frappe.ui.form.on("AMC Contract", {
	refresh(frm) {
		if (frm.is_new()) return;
		if (frm.doc.docstatus < 2) {
			frm.add_custom_button(__("Generate Visit Schedule"), () => {
				frappe.call({
					method: AMC_CONTRACT + "generate_visit_schedule",
					args: { name: frm.doc.name },
					freeze: true,
				});
			}, __("Actions"));
			frm.add_custom_button(__("Create Renewal"), () => {
				frappe.call({
					method: AMC_CONTRACT + "create_renewal",
					args: { name: frm.doc.name },
					freeze: true,
					callback: (r) => r.message && frappe.set_route("Form", "AMC Contract", r.message),
				});
			}, __("Actions"));
		}
	},
});
