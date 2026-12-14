"""Authenticated field-work punches. HRMS owns attendance calculation.

Forgotten check-outs (`close_forgotten`, every 15 minutes): anyone still checked in at Work Time Settings' latest
check-out time gets one reminder. Anyone still checked in at its automatic check-out time is checked out by the
system, with their time recorded until the latest check-out time; that punch carries device_id SYSTEM_DEVICE and the
timesheet a note that says so.

Each POST is one Frappe transaction: timesheet, photo and punch succeed together.
Employee row locks serialize Techy App retries and simultaneous phone requests.
No attendance status, shift or employee ID is accepted from the client.

Times are the server's, with one exception: a check-in, check-out or photo made on a phone without signal is
sent later with the time it happened on the phone (`at`). That is accepted only while Work Time Settings allows
offline punches, only for the last OFFLINE_HOURS, never in the future and never before the punch it follows.
Such punches carry device_id OFFLINE_DEVICE and a note with both times, so HR can find and review them.
"""
import base64
import binascii
import io
from html import escape
import math
from datetime import datetime, timedelta

import frappe
from frappe import _
from frappe.utils import get_datetime, get_time, now_datetime

from projectit.replay import idempotent
from projectit.work_time import split_work_time

OFFLINE_HOURS = 24
OFFLINE_DEVICE = "Techy App (offline)"
SYSTEM_DEVICE = "Techy App (system)"
DEFAULT_LATEST = "21:00:00"
DEFAULT_AUTO = "00:00:00"
REMINDER = "You are still checked in. Please check out in Techy Work."


def _employee(lock=False):
    if frappe.session.user == "Guest":
        frappe.throw(_("Please sign in."), frappe.PermissionError)
    employees = frappe.get_all(
        "Employee", filters={"user_id": frappe.session.user, "status": "Active"},
        fields=["name", "company"], limit_page_length=2,
    )
    if len(employees) != 1:
        frappe.throw(_("Your account must be linked to exactly one active Employee."), frappe.PermissionError)
    employee = employees[0]
    if lock:
        frappe.db.get_value("Employee", employee.name, "name", for_update=True)
    from projectit.api import has_app
    if not has_app("WorkIT"):
        frappe.throw(_("Techy Work access is required."), frappe.PermissionError)
    return employee


def _coordinates(latitude, longitude):
    try:
        lat, lon = float(latitude), float(longitude)
        if not math.isfinite(lat) or not math.isfinite(lon) or not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise ValueError
    except (TypeError, ValueError):
        frappe.throw(_("A valid GPS location is required."))
    return lat, lon


def _photo(content, filename, timesheet):
    from PIL import Image
    try:
        image = base64.b64decode(content, validate=True)
        with Image.open(io.BytesIO(image)) as photo:
            if photo.format not in ("PNG", "JPEG"):
                raise ValueError
            extension = "png" if photo.format == "PNG" else "jpg"
            photo.verify()
    except (ValueError, TypeError, binascii.Error, OSError):
        frappe.throw(_("Please capture a valid PNG or JPEG photo."))
    # Generate the filename on the server; keep employee photos private.
    frappe.get_doc({
        "doctype": "File", "file_name": f"techy-{frappe.generate_hash(length=12)}.{extension}",
        "attached_to_doctype": "Timesheet", "attached_to_name": timesheet,
        "is_private": 1, "content": image,
    }).insert()


def _active_timesheet(employee, lock=False):
    rows = frappe.db.sql("""
        SELECT DISTINCT t.name
        FROM `tabTimesheet` t
        INNER JOIN `tabEmployee Checkin` c ON c.custom_timesheet = t.name
        WHERE t.employee = %(employee)s AND t.docstatus = 0
          AND c.employee = t.employee AND c.log_type = 'IN'
        ORDER BY t.name
        LIMIT 2
    """ + (" FOR UPDATE" if lock else ""), {"employee": employee}, as_dict=True)
    if len(rows) > 1:
        frappe.throw(_("Multiple open check-ins exist. Ask your manager to reconcile them before continuing."))
    if rows:
        return frappe.get_doc("Timesheet", rows[0].name, for_update=lock)


def _summary(doc):
    return {
        "name": doc.name, "project": doc.parent_project,
        "project_name": frappe.db.get_value("Project", doc.parent_project, "project_name"),
        "from_time": min(get_datetime(row.from_time) for row in doc.time_logs),
        "note": doc.note or "", "docstatus": doc.docstatus,
        "task": doc.time_logs[0].get("task") if doc.time_logs else None,
    }


def _geolocation(latitude, longitude):
    """GeoJSON for the checkin's map field, in the same shape HRMS writes (coordinates are [long, lat])."""
    return frappe.as_json({"type": "FeatureCollection", "features": [{"type": "Feature", "properties": {},
        "geometry": {"type": "Point", "coordinates": [longitude, latitude]}}]}, indent=None)


def _when(at, after=None):
    """(time of the punch, recorded offline?). Without `at` it is now; see the module docstring for `at`."""
    now = now_datetime().replace(microsecond=0)
    if not at:
        return now, False
    settings = frappe.get_single("Work Time Settings")
    if not settings.get("allow_offline_punches"):
        frappe.throw(_("Offline check-in and check-out are turned off. Check in again now that you are online."))
    try:
        when = get_datetime(at).replace(microsecond=0)
    except (TypeError, ValueError):
        frappe.throw(_("The time recorded on the phone is not valid."))
    from datetime import timedelta
    if when > now + timedelta(minutes=2):
        frappe.throw(_("The time recorded on the phone is in the future. Check the phone's clock."))
    if when < now - timedelta(hours=OFFLINE_HOURS):
        frappe.throw(_("This was recorded offline more than {0} hours ago. Ask your manager to enter it.").format(OFFLINE_HOURS))
    if after and when <= get_datetime(after):
        frappe.throw(_("The time recorded on the phone is before your check-in. Check the phone's clock."))
    return when, True


def _stamp(label, when, offline):
    text = f"{label} at {when}"
    return f"<p>{text} (recorded offline, received {now_datetime().replace(microsecond=0)})</p>" if offline else f"<p>{text}</p>"


def _punch(employee, timesheet, log_type, timestamp, latitude, longitude, device_id=None):
    log = frappe.get_doc({
        "doctype": "Employee Checkin", "employee": employee, "device_id": device_id,
        "custom_timesheet": timesheet, "log_type": log_type, "time": timestamp,
        "latitude": latitude, "longitude": longitude, "skip_auto_attendance": 0,
    })
    if latitude is not None and longitude is not None:
        # HRMS fills this only when HR Settings geolocation tracking is on; set it so Desk always shows the pin.
        log.geolocation = _geolocation(latitude, longitude)
    # Use normal permissions and HRMS validation (shift lookup and geofencing included).
    log.insert()
    return log


@frappe.whitelist()
def get_active_session():
    employee = _employee()
    doc = _active_timesheet(employee.name)
    if doc:
        doc.check_permission("read")
        return _summary(doc)


@frappe.whitelist(methods=["POST"])
def check_in(project, latitude, longitude, photo, filename=None, task=None, at=None):
    employee = _employee(lock=True)
    latitude, longitude = _coordinates(latitude, longitude)
    active = _active_timesheet(employee.name, lock=True)
    if active:
        active.check_permission("read")
        if active.parent_project != project or (task and active.time_logs[0].get("task") != task):
            frappe.throw(_("Check out of your current project first."))
        return _summary(active)
    if task:
        from projectit.tasks import _task
        task_doc = _task(task)
        if task_doc.project != project or task_doc.is_group or task_doc.status in ("Completed", "Cancelled"):
            frappe.throw(_("Choose an open task in the selected project."))
        if not frappe.db.exists("ToDo", {"reference_type": "Task", "reference_name": task,
                "allocated_to": frappe.session.user, "status": "Open"}):
            frappe.throw(_("The task must be assigned to you."), frappe.PermissionError)
    project_doc = frappe.get_doc("Project", project)
    project_doc.check_permission("read")
    if project_doc.status != "Open":
        frappe.throw(_("This project is not open."))
    allocation = frappe.db.sql("""
        SELECT e.name FROM `tabEmployee Allocation Instruction` e
        INNER JOIN `tabProject Allocation and Instrucions` p ON p.name = e.parent
        WHERE p.project = %(project)s AND e.employee = %(employee)s
          AND e.parenttype = 'Project Allocation and Instrucions'
        LIMIT 1
    """, {"project": project, "employee": employee.name})
    if not allocation:
        frappe.throw(_("You are not allocated to this project."), frappe.PermissionError)
    last_out = frappe.db.sql("""SELECT MAX(time) FROM `tabEmployee Checkin`
        WHERE employee = %(employee)s AND log_type = 'OUT'""", {"employee": employee.name}) if at else None
    timestamp, offline = _when(at, last_out[0][0] if last_out and last_out[0] else None)
    doc = frappe.get_doc({
        "doctype": "Timesheet", "employee": employee.name, "company": employee.company,
        "parent_project": project, "customer": project_doc.customer,
        "note": _stamp("Check in", timestamp, offline),
        "time_logs": [{"from_time": timestamp, "project": project, "task": task}],
    })
    doc.insert()
    _punch(employee.name, doc.name, "IN", timestamp, latitude, longitude, *([OFFLINE_DEVICE] if offline else []))
    _photo(photo, filename, doc.name)
    return _summary(doc)


@frappe.whitelist(methods=["POST"])
def check_out(timesheet, latitude, longitude, photo, filename=None, at=None):
    employee = _employee(lock=True)
    latitude, longitude = _coordinates(latitude, longitude)
    doc = frappe.get_doc("Timesheet", timesheet, for_update=True)
    if doc.employee != employee.name:
        frappe.throw(_("You can only check out your own timesheet."), frappe.PermissionError)
    doc.check_permission("write")
    punches = frappe.db.sql("""
        SELECT name, log_type, time FROM `tabEmployee Checkin`
        WHERE custom_timesheet = %(timesheet)s AND employee = %(employee)s
        ORDER BY time ASC FOR UPDATE
    """, {"timesheet": doc.name, "employee": employee.name}, as_dict=True)
    if doc.docstatus == 1 and any(p.log_type == "OUT" for p in punches):
        return _summary(doc)  # Retry after a lost success response.
    if doc.docstatus != 0 or any(p.log_type == "OUT" for p in punches):
        frappe.throw(_("This timesheet is not an open Techy App check-in."))
    start = _single_start(punches)
    timestamp, offline = _when(at, start)
    settings = frappe.get_single("Work Time Settings")
    if not _settings_ready(settings):
        frappe.throw(_("Ask your manager to configure all Work Time Settings before checkout."))
    _finish(doc, employee.name, start, timestamp, settings, _stamp("Check out", timestamp, offline), latitude,
        longitude, OFFLINE_DEVICE if offline else None)
    _photo(photo, filename, doc.name)
    return _summary(doc)


def _single_start(punches):
    starts = [get_datetime(p.time) for p in punches if p.log_type == "IN"]
    if len(starts) != 1:
        frappe.throw(_("A single linked IN log is required. Ask your manager to reconcile this timesheet."))
    return starts[0]


def _settings_ready(settings):
    return all(settings.get(field) is not None and settings.get(field) != "" for field in (
        "start_time", "end_time", "regular_time_activity_type",
    ))


def _finish(doc, employee, start, timestamp, settings, note, latitude, longitude, device_id=None):
    """Split the open check-in into regular and overtime rows, submit it and record the OUT punch."""
    try:
        segments = split_work_time(start, timestamp, get_time(settings.start_time), get_time(settings.end_time))
    except ValueError as error:
        frappe.throw(_(str(error)))
    task_names = {row.get("task") for row in doc.time_logs}
    if len(task_names) > 1:
        frappe.throw(_("This timesheet contains multiple tasks. Ask your manager to review it before checkout."))
    task_name = next(iter(task_names), None)
    # No overtime activity type: time after the end of the day is extended work, recorded as regular time.
    overtime = settings.over_time_activity_type or settings.regular_time_activity_type
    doc.set("time_logs", [])
    for begin, end, regular in segments:
        doc.append("time_logs", {
            "from_time": begin, "to_time": end, "project": doc.parent_project, "task": task_name,
            "activity_type": settings.regular_time_activity_type if regular else overtime,
        })
    doc.note = (doc.note or "") + note
    # An open check-in checked by the caller: field staff (or the scheduler) submit it here without a general
    # right to submit timesheets in ERPNext.
    doc.flags.ignore_permissions = True
    doc.submit()
    _punch(employee, doc.name, "OUT", timestamp, latitude, longitude, device_id)


def _limits(start, latest, auto):
    """(when a reminder is due, when the system checks out) for a check-in made at `start`."""
    cutoff = max(datetime.combine(start.date(), latest), start)
    deadline = datetime.combine(cutoff.date(), auto)
    if deadline <= cutoff:
        deadline += timedelta(days=1)
    return cutoff, deadline


def close_forgotten():
    """Scheduler (every 15 minutes): remind anyone still checked in at the latest check-out time, and check out,
    as the system, anyone still checked in at the automatic check-out time."""
    settings = frappe.get_single("Work Time Settings")
    latest = get_time(settings.get("latest_check_out_time") or DEFAULT_LATEST)
    auto = get_time(settings.get("auto_check_out_time") or DEFAULT_AUTO)
    now = now_datetime().replace(microsecond=0)
    rows = frappe.db.sql("""
        SELECT t.name, t.employee, MIN(c.time) AS start, COUNT(*) AS ins
        FROM `tabTimesheet` t
        INNER JOIN `tabEmployee Checkin` c
            ON c.custom_timesheet = t.name AND c.employee = t.employee AND c.log_type = 'IN'
        WHERE t.docstatus = 0 AND NOT EXISTS (
            SELECT 1 FROM `tabEmployee Checkin` o WHERE o.custom_timesheet = t.name AND o.log_type = 'OUT')
        GROUP BY t.name, t.employee
    """, as_dict=True)
    for row in rows:
        start = get_datetime(row.start)
        cutoff, deadline = _limits(start, latest, auto)
        if row.ins != 1 or now < cutoff:
            continue
        user = frappe.db.get_value("Employee", row.employee, "user_id")
        try:
            if now >= deadline:
                if not _settings_ready(settings):
                    continue
                end = cutoff if cutoff > start else deadline
                _system_check_out(row.name, row.employee, end, now, settings)
                _tell(user, row.name, _("You were checked out by the system at {0}. Your time was recorded until {1}.")
                    .format(_clock(now), _clock(end)))
            elif user and not frappe.db.exists("Notification Log", {"for_user": user, "document_type": "Timesheet",
                    "document_name": row.name, "subject": REMINDER}):
                _tell(user, row.name, REMINDER)
        except Exception:
            frappe.db.rollback()
            frappe.log_error(title=f"Techy check-out for {row.name}")
        else:
            frappe.db.commit()


def _system_check_out(timesheet, employee, end, now, settings):
    frappe.db.get_value("Employee", employee, "name", for_update=True)
    doc = frappe.get_doc("Timesheet", timesheet, for_update=True)
    punches = frappe.db.sql("""SELECT name, log_type, time FROM `tabEmployee Checkin`
        WHERE custom_timesheet = %(timesheet)s AND employee = %(employee)s FOR UPDATE""",
        {"timesheet": timesheet, "employee": employee}, as_dict=True)
    if doc.docstatus != 0 or any(p.log_type == "OUT" for p in punches):
        return  # checked out since the list was read
    start = _single_start(punches)
    note = "<p>{0}</p>".format(escape(_("Checked out by the system at {0}, because no check-out was made. Time recorded "
        "until {1}.").format(now, end)))
    _finish(doc, employee, start, end, settings, note, None, None, SYSTEM_DEVICE)


def _clock(when):
    return frappe.utils.format_datetime(when, "h:mm a")


def _tell(user, timesheet, subject):
    if user:
        frappe.get_doc({"doctype": "Notification Log", "for_user": user, "type": "Alert",
            "document_type": "Timesheet", "document_name": timesheet, "subject": subject}).insert(ignore_permissions=True)


@frappe.whitelist()
def get_attendance_status():
    employee = _employee()
    # Scope these reads to the signed-in employee; never accept an employee ID.
    records = frappe.get_all("Attendance", filters={
        "employee": employee.name, "docstatus": ["<", 2],
    }, fields=["name", "attendance_date", "status", "docstatus", "shift", "working_hours"],
        order_by="attendance_date desc", limit_page_length=14)
    logs = frappe.get_all("Employee Checkin", filters={
        "employee": employee.name, "custom_timesheet": ["is", "set"],
    }, fields=["name", "log_type", "time", "shift", "offshift", "skip_auto_attendance", "attendance"],
        order_by="time desc", limit_page_length=1)
    message = _("Check in and out to record your working time. Attendance is calculated using your HRMS shift rules.")
    if logs:
        log = logs[0]
        if log.attendance:
            message = _("Your latest check-in has been processed by HRMS. See your attendance below.")
        elif log.skip_auto_attendance:
            message = _("Your latest check-in needs HR review: HRMS has skipped it for auto-attendance.")
        elif log.offshift or not log.shift:
            message = _("Your latest check-in is outside an assigned shift. Ask HR to check your shift assignment and punch window.")
        else:
            shift = frappe.get_cached_doc("Shift Type", log.shift)
            if not shift.enable_auto_attendance or not shift.process_attendance_after or not shift.last_sync_of_checkin:
                message = _("Your shift's auto-attendance setup is incomplete. Ask HR to enable it and configure the processing dates.")
            elif get_datetime(log.time) < get_datetime(shift.process_attendance_after):
                message = _("Your latest check-in is before the shift's attendance processing start date. Ask HR to review the shift settings.")
            elif log.log_type == "IN":
                message = _("Checked in. Check out when you finish; attendance will be calculated after your shift is processed.")
            else:
                message = _("Checked out. Attendance is pending HRMS shift processing; this does not yet mean Present.")
    return {"message": message, "records": records}


@frappe.whitelist(methods=["POST"])
@idempotent
def add_photo(timesheet, photo, caption="", at=None):
    employee = _employee(lock=True)
    doc = frappe.get_doc("Timesheet", timesheet, for_update=True)
    if doc.employee != employee.name:
        frappe.throw(_("You can only update your own timesheet."), frappe.PermissionError)
    doc.check_permission("write")
    if doc.docstatus != 0:
        frappe.throw(_("Photo updates require an open timesheet."))
    _photo(photo, None, doc.name)
    text = escape(str(caption or "")[:2000])
    when, offline = _when(at)
    doc.note = (doc.note or "") + _stamp("Photo update", when, offline)[:-4] + f": {text}</p>"
    doc.save()
    return _summary(doc)
