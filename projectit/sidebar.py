# Copyright (c) 2026, Norwa Group and contributors
# License: GNU General Public License v3. See license.txt
#
# Puts "Project Summary" in the Projects sidebar, under Home.
#
# The Projects sidebar is ERPNext's, so it is not edited. Frappe v16 keeps site changes to an app's
# sidebar in a site layer (Custom Sidebar), the same layer an admin edits from the sidebar's
# Edit menu, so the link is added there. It is added once: if an admin later removes or moves it,
# a later migrate leaves their choice alone.

import json

import frappe

MODULE = "Projects"
DONE_FLAG = "projectit_project_summary_in_sidebar"
ITEM = {
	"type": "Link",
	"link_type": "Page",
	"link_to": "project-summary",
	"label": "Project Summary",
	"icon": "layout-dashboard",
}


def add_project_summary_to_sidebar():
	if frappe.db.get_default(DONE_FLAG):
		return

	try:
		from frappe.desk.doctype.custom_sidebar.address import SidebarAddress
		from frappe.desk.doctype.custom_sidebar.arrangement import is_anchored
		from frappe.desk.doctype.custom_sidebar.custom_sidebar import append_once, base_items
		from frappe.desk.doctype.sidebar.sidebar import item_key
		from frappe.desk.doctype.sidebar_item.sidebar_item import payload_columns
	except ImportError:
		# an older Frappe with no layered sidebar: the page still opens at /app/project-summary
		return

	if not frappe.db.exists("Sidebar", {"module": MODULE}):
		return

	try:
		home = next(
			(row for row in base_items(MODULE) if payload_columns(row) == ("Link", "Workspace")),
			None,
		)
		added = False
		for layer in SidebarAddress.of(module=MODULE).layers_for_an_addition(None):
			item = dict(ITEM)
			# An anchored row lands right after Home. Only in a layer that is new or already
			# anchored: anchoring a row in a layer an admin saved as a whole arrangement would change
			# how that whole layer is read. There the row goes at the end instead.
			if home and (not layer.sidebar_items or is_anchored(layer.sidebar_items)):
				item["anchors"] = json.dumps([{"after": item_key(home)}])
			append_once(layer, item, ignore_permissions=True)
			added = added or any(item_key(row) == item_key(ITEM) for row in layer.sidebar_items)

		if added:
			frappe.db.set_default(DONE_FLAG, "1")
	except Exception:
		# the dashboard still works from its URL; a sidebar link is not worth failing a migrate for
		frappe.log_error(title="Project Summary: sidebar link")
