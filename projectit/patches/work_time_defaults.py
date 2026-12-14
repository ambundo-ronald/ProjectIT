"""Fill Norwa's working day and check-out limits into Work Time Settings where they are still empty."""
import frappe

VALUES = {"start_time": "08:00:00", "end_time": "17:00:00", "latest_check_out_time": "21:00:00",
    "auto_check_out_time": "00:00:00"}


def execute():
    for field, value in VALUES.items():
        if not frappe.db.get_single_value("Work Time Settings", field):
            frappe.db.set_single_value("Work Time Settings", field, value)
