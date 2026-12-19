// AMC Tracker: "Choose Asset" on the Purchase Order.
// Tags a repair / service PO with the AMC Asset(s) the work is for. Only assets of the PO's Company are shown:
// first the asset type, then the assets inside it (search + Site / Status / AMC / Make filters).
// Server side: amc_tracker.erp_link (picker_data, validate_po_assets, work_rows).
(() => {
	const METHOD = "amc_tracker.erp_link.picker_data";
	const TABLE = "amc_assets";
	const MAX_ROWS = 300;
	const e = (s) => frappe.utils.escape_html(s == null ? "" : String(s));

	const ASSET_PILL = { "In use": "green", Standby: "blue", "Under repair": "orange", Retired: "gray" };
	const AMC_PILL = { Active: "green", Expiring: "orange", Expired: "red", "No AMC": "gray", Upcoming: "blue" };
	const pill = (map, s) => (s ? `<span class="indicator-pill ${map[s] || "gray"}">${e(s)}</span>` : "");
	const SEARCH_ICON =
		'<svg width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg>';

	const CSS = `
.amcpk-co{color:var(--text-muted);font-size:var(--text-sm);margin-bottom:10px}
.amcpk-co b{color:var(--text-color)}
.amcpk-crumb{margin:12px 0 8px;font-size:var(--text-sm);color:var(--text-muted);display:flex;gap:6px;align-items:center;flex-wrap:wrap}
.amcpk-crumb .step{display:inline-grid;place-items:center;width:20px;height:20px;border-radius:50%;background:var(--primary);color:#fff;font-size:11px;font-weight:700}
.amcpk-crumb a{cursor:pointer;color:var(--primary)}
.amcpk-types{display:grid;grid-template-columns:repeat(auto-fill,minmax(190px,1fr));gap:8px}
.amcpk-type{display:flex;gap:10px;align-items:center;text-align:left;border:1px solid var(--border-color);border-radius:var(--border-radius-md);padding:10px;background:var(--card-bg);cursor:pointer;width:100%}
.amcpk-type:hover:not([disabled]){border-color:var(--primary)}
.amcpk-type[disabled]{opacity:.45;cursor:not-allowed}
.amcpk-ic{width:38px;height:38px;border-radius:8px;background:var(--subtle-fg);display:grid;place-items:center;font-size:10px;font-weight:700;font-family:var(--font-family-monospace,monospace);flex:none}
.amcpk-type b{display:block;font-size:var(--text-sm);color:var(--text-color)}
.amcpk-type .c{font-size:var(--text-xs);color:var(--text-muted)}
.amcpk-type .s{margin-left:auto;flex:none}
.amcpk-filters{display:flex;gap:6px;flex-wrap:wrap;align-items:center;margin-bottom:8px}
.amcpk-filters select{width:auto;max-width:240px;height:28px;padding:0 8px;font-size:var(--text-sm)}
.amcpk-filters label{margin:0;font-size:var(--text-sm);display:flex;gap:6px;align-items:center;color:var(--text-muted)}
.amcpk-filters .cnt{margin-left:auto;font-size:var(--text-sm);color:var(--text-muted)}
.amcpk-list{max-height:52vh;overflow:auto;border:1px solid var(--border-color);border-radius:var(--border-radius-md)}
.amcpk-list table{margin:0;width:100%}
.amcpk-list th{position:sticky;top:0;background:var(--subtle-fg);z-index:1;font-weight:500;font-size:var(--text-xs);color:var(--text-muted);white-space:nowrap;padding:8px}
.amcpk-list td{font-size:var(--text-sm);white-space:nowrap;vertical-align:middle;padding:7px 8px;border-top:1px solid var(--border-color)}
.amcpk-list tr[data-asset]{cursor:pointer}
.amcpk-list tr[data-asset]:hover td{background:var(--subtle-fg)}
.amcpk-list tr.sel td{background:var(--subtle-accent)}
.amcpk-list .mono{font-family:var(--font-family-monospace,monospace);font-size:var(--text-xs)}
.amcpk-sel{margin-top:10px;display:flex;gap:6px;flex-wrap:wrap;align-items:center;font-size:var(--text-sm);color:var(--text-muted)}
.amcpk-chip{display:inline-flex;align-items:center;border-radius:999px;background:var(--subtle-accent);color:var(--text-color);padding:1px 2px 1px 9px;font-family:var(--font-family-monospace,monospace);font-size:var(--text-xs)}
.amcpk-chip a{padding:0 6px;cursor:pointer;color:var(--text-muted)}
.amcpk-empty{padding:24px;text-align:center;color:var(--text-muted)}
`;

	frappe.ui.form.on("Purchase Order", {
		setup(frm) {
			frappe.dom.set_style(CSS, "amc-po-asset-picker");
		},
		refresh(frm) {
			if (!frm.fields_dict[TABLE]) return; // fields not created on this site yet
			frm.set_df_property(TABLE, "cannot_add_rows", 1); // rows come only from Choose Asset, with the company filter
			frm.toggle_display("amc_choose_asset", frm.doc.docstatus < 2);
		},
		amc_choose_asset(frm) {
			open_picker(frm);
		},
		company(frm) {
			const rows = frm.doc[TABLE] || [];
			if (frm.doc.docstatus !== 0 || !rows.length) return;
			if (rows.some((r) => r.campus && r.campus !== frm.doc.company)) {
				frm.clear_table(TABLE);
				frm.refresh_field(TABLE);
				frappe.show_alert({
					message: __("Company changed — assets tagged for the previous company were removed"),
					indicator: "orange",
				});
			}
		},
	});

	function open_picker(frm) {
		if (frm.doc.docstatus === 2) return;
		if (!frm.doc.company) {
			frappe.msgprint(__("Please select a Company first, then click Choose Asset."));
			return;
		}
		frappe
			.call({ method: METHOD, args: { company: frm.doc.company }, freeze: true, freeze_message: __("Loading assets…") })
			.then((r) => new AssetPicker(frm, r.message || {}).show());
	}

	class AssetPicker {
		constructor(frm, data) {
			this.frm = frm;
			this.company = data.company || frm.doc.company;
			this.assets = data.assets || [];
			this.byId = new Map(this.assets.map((a) => [a.name, a]));
			const prefix = {};
			(data.types || []).forEach((t) => (prefix[t.name] = t.id_prefix));
			// types from the master, plus any type an asset still uses after it was disabled
			const names = [...new Set([...(data.types || []).map((t) => t.name), ...this.assets.map((a) => a.asset_type).filter(Boolean)])];
			this.types = names.map((n) => ({ name: n, prefix: prefix[n] || "AST" }));
			this.sel = new Set((frm.doc[TABLE] || []).map((r) => r.asset).filter(Boolean));
			this.orig = new Set(this.sel);
			this.f = { type: "", q: "", site: "", status: "", amc: "", make: "", retired: false };

			this.d = new frappe.ui.Dialog({
				title: __("Choose Asset"),
				size: "extra-large",
				fields: [{ fieldtype: "HTML", fieldname: "body" }],
				primary_action_label: __("Add to PO"),
				primary_action: () => this.apply(),
			});
			this.$b = this.d.fields_dict.body.$wrapper;
			this.$b.html(`<div class="amcpk">
				<div class="amcpk-co">${__("Company")}: <b>${e(this.company)}</b> — ${__("showing assets of this company only")}</div>
				<input type="search" class="form-control amcpk-q" autocomplete="off"
					placeholder="${e(__("Search by asset ID, name, serial no. or make (e.g. AC-012)"))}">
				<div class="amcpk-crumb"></div>
				<div class="amcpk-body"></div>
				<div class="amcpk-sel"></div>
			</div>`);
			this.bind();
			this.render();
		}

		show() {
			this.d.show();
			setTimeout(() => this.$b.find(".amcpk-q").trigger("focus"), 250);
		}

		live() {
			return this.assets.filter((a) => this.f.retired || a.asset_status !== "Retired");
		}

		bind() {
			const $b = this.$b;
			let t;
			$b.on("input", ".amcpk-q", (ev) => {
				clearTimeout(t);
				t = setTimeout(() => {
					this.f.q = ev.target.value || "";
					this.render();
				}, 120);
			});
			$b.on("click", ".amcpk-type", (ev) => {
				const btn = ev.currentTarget;
				if (btn.disabled) return;
				this.f.type = btn.dataset.type;
				this.render();
			});
			$b.on("click", ".amcpk-home", () => {
				Object.assign(this.f, { type: "", site: "", status: "", amc: "", make: "" });
				this.render();
			});
			$b.on("click", ".amcpk-clear", () => {
				this.f.q = "";
				$b.find(".amcpk-q").val("");
				this.render();
			});
			$b.on("change", "[data-f]", (ev) => {
				const el = ev.target;
				this.f[el.dataset.f] = el.type === "checkbox" ? el.checked : el.value;
				this.render();
			});
			$b.on("click", "tr[data-asset]", (ev) => {
				const id = ev.currentTarget.dataset.asset;
				this.sel.has(id) ? this.sel.delete(id) : this.sel.add(id);
				this.render();
			});
			$b.on("click", ".amcpk-unsel", (ev) => {
				this.sel.delete(ev.currentTarget.dataset.asset);
				this.render();
			});
		}

		render() {
			const f = this.f;
			const q = f.q.trim().toLowerCase();
			const $crumb = this.$b.find(".amcpk-crumb");
			if (f.type) {
				$crumb.html(`<span class="step">2</span><a class="amcpk-home">${__("Asset types")}</a> › <b>${e(f.type)}</b>${
					q ? ` <span>· “${e(f.q)}”</span>` : ""
				}`);
			} else if (q) {
				$crumb.html(
					`<span class="step">${SEARCH_ICON}</span>${__("Search across all types")}: <b>“${e(f.q)}”</b> <a class="amcpk-clear">${__("Clear")}</a>`
				);
			} else {
				$crumb.html(`<span class="step">1</span><b>${__("Choose an asset type")}</b> — ${__("then select the assets inside it")}`);
			}
			this.$b.find(".amcpk-body").html(!f.type && !q ? this.typesHTML() : this.listHTML(q));
			this.renderSel();
		}

		typesHTML() {
			if (!this.assets.length) {
				return `<div class="amcpk-empty">${__("Company {0} has no assets in AMC Tracker.", [e(this.company)])}</div>`;
			}
			const live = this.live();
			return `<div class="amcpk-types">${this.types
				.map((t) => {
					const n = live.filter((a) => a.asset_type === t.name).length;
					const s = [...this.sel].filter((id) => (this.byId.get(id) || {}).asset_type === t.name).length;
					return `<button type="button" class="amcpk-type" data-type="${e(t.name)}" ${n ? "" : "disabled"}>
						<span class="amcpk-ic">${e(t.prefix)}</span>
						<span><b>${e(t.name)}</b><span class="c">${n === 1 ? __("1 asset") : __("{0} assets", [n])}</span></span>
						${s ? `<span class="s indicator-pill blue">${s} ✓</span>` : ""}
					</button>`;
				})
				.join("")}</div>`;
		}

		listHTML(q) {
			const f = this.f;
			const pool = this.assets.filter((a) => !f.type || a.asset_type === f.type);
			const rows = pool.filter(
				(a) =>
					(f.retired || a.asset_status !== "Retired") &&
					(!f.site || a.site_building === f.site) &&
					(!f.status || a.asset_status === f.status) &&
					(!f.amc || a.amc_status === f.amc) &&
					(!f.make || a.make === f.make) &&
					(!q ||
						[a.name, a.asset_name, a.serial_no, a.make, a.model, a.capacity, a.site_building, a.exact_location, a.asset_type, a.asset_type_other]
							.filter(Boolean)
							.join(" ")
							.toLowerCase()
							.includes(q))
			);
			// option text keeps the filter name, so a chosen filter still reads "Site / building: Admin Block"
			const opt = (key, label, vals) => {
				const list = [...new Set(vals.filter(Boolean))].sort();
				return `<select class="form-control" data-f="${key}" aria-label="${e(label)}"><option value="">${e(label)}: ${__("All")}</option>${list
					.map((v) => `<option value="${e(v)}" ${f[key] === v ? "selected" : ""}>${e(label)}: ${e(v)}</option>`)
					.join("")}</select>`;
			};
			const shown = rows.slice(0, MAX_ROWS);
			const showType = !f.type;
			const body = shown.length
				? shown
						.map((a) => {
							const on = this.sel.has(a.name);
							const type = a.asset_type === "Other" && a.asset_type_other ? `Other · ${a.asset_type_other}` : a.asset_type;
							return `<tr data-asset="${e(a.name)}" class="${on ? "sel" : ""}">
								<td><input type="checkbox" ${on ? "checked" : ""} tabindex="-1"></td>
								<td class="mono"><b>${e(a.name)}</b></td>
								<td>${e(a.asset_name)}${a.capacity ? ` <span class="text-muted">· ${e(a.capacity)}</span>` : ""}</td>
								${showType ? `<td>${e(type)}</td>` : ""}
								<td>${e([a.make, a.model].filter(Boolean).join(" "))}</td>
								<td class="mono">${e(a.serial_no)}</td>
								<td>${e(a.site_building)}${a.exact_location ? ` <span class="text-muted">· ${e(a.exact_location)}</span>` : ""}</td>
								<td>${pill(ASSET_PILL, a.asset_status)}</td>
								<td>${pill(AMC_PILL, a.amc_status)}</td>
							</tr>`;
						})
						.join("")
				: `<tr><td colspan="9" class="amcpk-empty">${__("No matching assets in this company. Change the search or filters.")}</td></tr>`;
			return `<div class="amcpk-filters">
					${opt("site", __("Site / building"), pool.map((a) => a.site_building))}
					${opt("status", __("Status"), pool.map((a) => a.asset_status))}
					${opt("amc", __("AMC"), pool.map((a) => a.amc_status))}
					${opt("make", __("Make"), pool.map((a) => a.make))}
					<label><input type="checkbox" data-f="retired" ${f.retired ? "checked" : ""}> ${__("Show retired")}</label>
					<span class="cnt">${
						rows.length > MAX_ROWS ? __("Showing first {0} of {1} — refine your search", [MAX_ROWS, rows.length]) : __("{0} asset(s)", [rows.length])
					}</span>
				</div>
				<div class="amcpk-list"><table><thead><tr><th></th><th>${__("Asset ID")}</th><th>${__("Asset name")}</th>${
					showType ? `<th>${__("Type")}</th>` : ""
				}<th>${__("Make / Model")}</th><th>${__("Serial no.")}</th><th>${__("Site · Location")}</th><th>${__("Status")}</th><th>${__("AMC")}</th></tr></thead><tbody>${body}</tbody></table></div>`;
		}

		changed() {
			return this.sel.size !== this.orig.size || [...this.sel].some((id) => !this.orig.has(id));
		}

		renderSel() {
			const sel = [...this.sel];
			this.$b.find(".amcpk-sel").html(
				sel.length
					? `${__("Selected")}: ` +
							sel.map((id) => `<span class="amcpk-chip">${e(id)}<a class="amcpk-unsel" data-asset="${e(id)}" title="${e(__("Remove"))}">×</a></span>`).join("")
					: __("No assets selected yet")
			);
			const label = this.orig.size ? __("Update PO ({0})", [sel.length]) : sel.length ? __("Add to PO ({0})", [sel.length]) : __("Add to PO");
			this.d.get_primary_btn().text(label).prop("disabled", !this.changed());
		}

		apply() {
			if (!this.changed()) return this.d.hide();
			const frm = this.frm;
			// drop the rows that were unticked; keep the others as they are (with their row names)
			(frm.doc[TABLE] || []).slice().forEach((r) => {
				if (!this.sel.has(r.asset)) frappe.model.clear_doc(r.doctype, r.name);
			});
			const have = new Set((frm.doc[TABLE] || []).map((r) => r.asset));
			let added = 0;
			this.sel.forEach((id) => {
				if (have.has(id)) return;
				const a = this.byId.get(id) || {};
				frm.add_child(TABLE, {
					asset: id,
					asset_name: a.asset_name,
					asset_type: a.asset_type,
					site_building: a.site_building,
					exact_location: a.exact_location,
					campus: this.company,
				});
				added++;
			});
			frm.refresh_field(TABLE);
			this.d.hide();
			if (frm.doc.docstatus === 1) {
				frm.save("Update");
			} else {
				frm.dirty();
				frappe.show_alert({
					message: added
						? __("{0} asset(s) tagged to this PO — save the PO to keep them", [added])
						: __("Assets updated — save the PO to keep the changes"),
					indicator: "green",
				});
			}
		}
	}
})();
