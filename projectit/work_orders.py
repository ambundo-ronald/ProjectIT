"""MaintainX-style work orders on native ERPNext Tasks (custom_work_order = 1).

Assignments are ToDos, checklist steps are child Tasks, activity is Task Comments
and photos are private Files, so everything stays visible in ERPNext Desk.
"""
from html import escape

import frappe
from frappe import _
from frappe.utils import cint, flt, get_datetime, getdate, now_datetime, nowdate

from projectit.replay import idempotent
from projectit import (billing, contractors, equipment as installed, failures, meters, ops, parts, permissions,
    procedures, ratings, service_report, sla, timer)

FIELDS = ["name", "subject", "status", "priority", "exp_end_date", "custom_work_category", "custom_asset",
    "custom_location", "custom_equipment", "custom_customer", "project", "is_group", "progress", "owner", "creation",
    "modified", "custom_respond_by", "custom_fix_by", "custom_started_at", "custom_completed_at", "custom_review_requested",
    "custom_on_way_at", "custom_on_way_by", "custom_eta_minutes", "custom_hold_reason"]
ON_WAY_HOURS = 12  # "On my way" again after this long is a new trip
ETA_CHOICES = (15, 30, 60, 120)
ON_WAY_LATE_MINUTES = 45  # an offline "On my way" older than this is recorded without messaging the customer
STATUSES = ("Open", "Working", "Pending Review", "Completed", "Cancelled")
PRIORITIES = ("Low", "Medium", "High", "Urgent")
CATEGORIES = ("Corrective", "Preventive", "Inspection", "Installation", "Safety", "Other")


def _assignees(names):
    """Open and completed (not cancelled) assignees for each Task name."""
    result = {name: [] for name in names}
    if names:
        for row in frappe.get_all("ToDo", filters={"reference_type": "Task", "reference_name": ["in", names],
                "status": ["!=", "Cancelled"]}, fields=["reference_name", "allocated_to"], order_by="creation asc"):
            if row.allocated_to not in result[row.reference_name]:
                result[row.reference_name].append(row.allocated_to)
    return result


def _mine():
    return frappe.get_all("ToDo", filters={"reference_type": "Task", "allocated_to": frappe.session.user,
        "status": ["!=", "Cancelled"]}, pluck="reference_name")


def _work_order(name, write=False):
    """A work order the caller may open: managers any; others their own, or (to read) an open unassigned one."""
    ops.system_user()
    doc = frappe.get_doc("Task", name, for_update=write)
    if not doc.custom_work_order:
        frappe.throw(_("{0} is not a work order.").format(name))
    # The app's own rule first, so people get a clear message rather than ERPNext's generic one.
    if contractors.is_contractor():
        # A contractor's owner and leads see all their contractor's jobs; crew the ones they are on. This is the rule
        # for reading (Task permissions from other apps, such as Taskist's owner-or-assignee rule, would hide a job
        # offered to a contractor); changes still go through Task permissions.
        if not contractors.sees_job(doc):
            frappe.throw(_("This job is not yours."), frappe.PermissionError)
        if write:
            contractors.check_can_work(doc)
            doc.check_permission("write")
        return doc
    if not ops.manager() and doc.owner != frappe.session.user and frappe.session.user not in _assignees([name])[name] \
            and (write or not permissions.is_available(doc)):
        frappe.throw(_("This work order is not assigned to you."), frappe.PermissionError)
    doc.check_permission("write" if write else "read")
    return doc


def _workflow():
    return frappe.db.get_value("Workflow", {"document_type": "Task", "is_active": 1}, "name")


@frappe.whitelist()
def list_work_orders(scope="mine", status=None, asset=None, location=None, search=None, start=0, page_length=None):
    ops.system_user()
    filters = {"custom_work_order": 1, "is_template": 0, "parent_task": ["is", "not set"]}
    if status == "Open":
        filters["status"] = ["in", ["Open", "Overdue"]]
    elif status == "Active":
        filters["status"] = ["not in", ["Completed", "Cancelled"]]
    elif status in STATUSES:
        filters["status"] = status
    for field, value in (("custom_asset", asset), ("custom_location", location)):
        if value:
            filters[field] = value
    or_filters = None
    if scope == "available":
        # Open work orders nobody is assigned to: anyone in Techy Ops may pick one up.
        taken = frappe.get_all("ToDo", filters={"reference_type": "Task", "status": ["!=", "Cancelled"]},
            pluck="reference_name", distinct=True)
        filters.update(status=["in", ["Open", "Overdue"]], name=["not in", taken or [""]])
    elif scope == "review":
        filters.update(status="Pending Review", custom_review_requested=1)
        if not ops.manager():
            or_filters = {"name": ["in", _mine() or [""]], "owner": frappe.session.user}
    elif scope != "all" or not ops.manager():
        or_filters = {"name": ["in", _mine() or [""]], "owner": frappe.session.user}
    if search:
        filters["subject"] = ["like", f"%{str(search).strip()[:80]}%"]
    start = max(0, cint(start))
    # The screen filters and counts what it loads, so it may ask for a large batch (at most 500).
    size = min(max(cint(page_length) or 100, 1), 500)
    rows = frappe.get_list("Task", filters=filters, or_filters=or_filters, fields=FIELDS,
        order_by="modified desc", limit_start=start, limit_page_length=size + 1)
    assigned = _assignees([row.name for row in rows])
    labels = ops.asset_names(row.custom_asset for row in rows)
    machines = installed.labels(row.custom_equipment for row in rows)
    for row in rows:
        row.assignees = ops.people(assigned[row.name])
        row.asset_name = labels.get(row.custom_asset)
        row.equipment = machines.get(row.custom_equipment)
    return {"work_orders": rows[:size], "has_more": len(rows) > size, "manager": ops.manager()}


@frappe.whitelist()
def get_work_order(name):
    return detail(_work_order(name))


def detail(doc):
    """A work order's page data; callers have checked access (get_work_order, or an authorised report)."""
    steps = frappe.get_all("Task", filters={"parent_task": doc.name, "is_template": 0},
        fields=["name", "subject", "status", "modified"], order_by="creation asc", limit_page_length=0)
    # Comments and files are read only after the Task permission check above.
    comments = frappe.get_all("Comment", filters={"reference_doctype": "Task", "reference_name": doc.name,
        "comment_type": ["in", ["Comment", "Info"]]}, fields=["name", "content", "comment_type", "comment_by",
        "comment_email", "creation"], order_by="creation asc", limit_page_length=200)
    for comment in comments:
        comment.content = ops.plain(comment.content)
    asset = None
    if doc.custom_asset:
        asset = frappe.db.get_value("Asset", doc.custom_asset, ["name", "asset_name", "location"], as_dict=True)
    request = None
    if doc.custom_work_request:
        request = frappe.db.get_value("Issue", doc.custom_work_request, ["name", "subject", "raised_by"], as_dict=True)
    can_write = bool(frappe.has_permission("Task", "write", doc=doc))
    if contractors.is_contractor():
        # Their crew work on the job; an owner or lead not on it reads it (accepting and choosing crew).
        can_write = can_write and doc.get("custom_contractor_state") == "Accepted" \
            and frappe.session.user in _assignees([doc.name])[doc.name]
    data = {"work_order": {field: doc.get(field) for field in FIELDS}, "description": ops.plain(doc.description),
        "assignees": ops.people(_assignees([doc.name])[doc.name]), "steps": steps, "comments": comments,
        "files": [f for f in ops.files("Task", doc.name) if not f.file_name.startswith("signature-")],
        "asset": asset, "request": request, "procedure": procedures.run_data(doc.name),
        "equipment": installed.summary(doc.custom_equipment),
        "parts": parts.summary(doc.name, can_write and doc.status not in ("Completed", "Cancelled")),
        "billing": billing.summary(doc, can_write),
        "meters": meters.for_machine(doc.custom_equipment, None if doc.custom_equipment else doc.custom_asset),
        "report": service_report.summary(doc, can_write), "timer": timer.summary(doc, can_write),
        "failure": failures.summary(doc, can_write), "rating": ratings.summary(doc),
        "promise": sla.summary(doc), "signoff": signoff(doc),
        "pm_log": doc.custom_asset_maintenance_log, "workflow": _workflow(), "can_write": can_write,
        "manager": ops.manager(), "mine": permissions.is_mine(doc),
        "can_take": not ops.manager() and permissions.is_available(doc), "on_way": on_way(doc)}
    return _for_contractor(data, doc) if contractors.is_contractor() else _with_contractor(data, doc)


def _with_contractor(data, doc):
    data["contractor"] = contractors.job_contractor(doc.name) if doc.get("custom_contractor") else None
    return data


def _for_contractor(data, doc):
    """What a contractor's people see of a job: the work, never our prices, invoices or internal reports."""
    data.update(billing=None, report=None, rating=None, can_take=False, manager=False)
    parts_data = data.get("parts")
    if parts_data:
        parts_data["rows"] = [{k: v for k, v in r.items() if k not in ("rate", "amount", "valuation_rate", "billing",
            "billing_set_by_manager")} for r in parts_data["rows"]]
        parts_data.update(chargeable_total=None, cost_total=None, can_approve=False, manager=False)
    data["contractor"] = contractors.job_contractor(doc.name)
    data["contractor_view"] = True
    return data


def on_way(doc):
    """The technician's trip to the customer: shown on the job, and whether "On my way" can be pressed now."""
    if not doc.get("custom_equipment") or not doc.get("custom_customer"):
        return None
    at = doc.get("custom_on_way_at")
    recent = bool(at) and (now_datetime() - get_datetime(at)).total_seconds() < ON_WAY_HOURS * 3600
    me = frappe.session.user
    going = doc.status in ("Open", "Overdue") and (me in _assignees([doc.name])[doc.name] or ops.manager())
    return {"at": at if recent else None, "by": frappe.utils.get_fullname(doc.custom_on_way_by) if recent and doc.get("custom_on_way_by") else None,
        "minutes": cint(doc.get("custom_eta_minutes")) or None if recent else None, "can_go": going and not recent,
        "choices": ETA_CHOICES}


@frappe.whitelist(methods=["POST"])
def on_my_way(name, minutes=None, at=None):
    """The technician sets off to the customer: the job records it and the customer's people are told.

    `at` is when it was tapped on a phone without signal. If that is more than ON_WAY_LATE_MINUTES ago, the time is
    recorded but the customer is not messaged: news that late would only confuse them."""
    doc = _work_order(name, write=True)
    if doc.status not in ("Open", "Overdue"):
        frappe.throw(_("On my way is for a job that has not started yet."))
    if not doc.get("custom_equipment") or not doc.get("custom_customer"):
        frappe.throw(_("On my way is for jobs at a customer's machine."))
    if frappe.session.user not in _assignees([doc.name])[doc.name] and not ops.manager():
        frappe.throw(_("Only someone on this job can say they are on the way."), frappe.PermissionError)
    minutes = cint(minutes) if cint(minutes) in ETA_CHOICES else None
    now = now_datetime()
    left = now
    if at:
        try:
            left = min(get_datetime(at), now)
        except (TypeError, ValueError):
            left = now
    late = (now - left).total_seconds() > ON_WAY_LATE_MINUTES * 60
    doc.db_set({"custom_on_way_at": left, "custom_on_way_by": frappe.session.user, "custom_eta_minutes": minutes})
    who = frappe.utils.get_fullname()
    doc.add_comment("Info", escape(_("{0} is on the way{1}.").format(who,
        _(" (about {0} min)").format(minutes) if minutes else "")
        + (_(" Sent from a phone without signal; the customer was not messaged.") if late else "")))
    if not late:
        from projectit import customer_notify
        customer_notify.on_the_way(doc, who.split(" ")[0], minutes)
    return get_work_order(doc.name)


def _steps(value):
    values = frappe.parse_json(value) if isinstance(value, str) else (value or [])
    if not isinstance(values, list) or len(values) > 50:
        frappe.throw(_("Provide at most 50 checklist steps."))
    return [ops.text(v, "each checklist step", 140) for v in values]


def create(subject, description=None, priority="Medium", category="Corrective", asset=None, location=None,
        assignees=None, due_date=None, steps=None, project=None, request=None, pm_log=None, procedure=None,
        ignore_permissions=False, equipment=None, service_contract=None, machine_down=False):
    """Create a work order; callers have already authorised the action. `machine_down` starts its downtime now."""
    from frappe.desk.form.assign_to import add
    subject = ops.text(subject, "a title", 140)
    description = ops.text(description, "a description", 4000, required=False)
    if priority not in PRIORITIES or category not in CATEGORIES:
        frappe.throw(_("Invalid priority or category."))
    assignees = ops.active_users(assignees)
    steps = _steps(steps)
    if asset:
        asset_location = frappe.db.get_value("Asset", asset, "location")
        if asset_location is None and not frappe.db.exists("Asset", asset):
            frappe.throw(_("Asset {0} was not found.").format(asset))
        location = location or asset_location
    customer = None
    if equipment:
        machine = frappe.db.get_value("Techy Equipment", equipment, ["customer", "status"], as_dict=True)
        if not machine or machine.status in installed.RETIRED:
            frappe.throw(_("Choose customer equipment that is in service."))
        customer = machine.customer
    if location and not frappe.db.exists("Location", location):
        frappe.throw(_("Location {0} was not found.").format(location))
    if project and frappe.db.get_value("Project", project, "status") != "Open":
        frappe.throw(_("Choose an open project."))

    def insert(title, parent=None, group=False, details=None):
        doc = frappe.get_doc({"doctype": "Task", "subject": title, "description": escape(details or ""),
            "parent_task": parent, "is_group": int(group), "priority": priority, "status": "Open",
            "exp_end_date": due_date or None, "project": project or None, "custom_work_order": int(not parent),
            "custom_work_category": category, "custom_asset": asset or None, "custom_location": location or None,
            "custom_equipment": equipment or None, "custom_customer": customer,
            "custom_service_contract": service_contract if not parent else None,
            "custom_work_request": request if not parent else None,
            "custom_asset_maintenance_log": pm_log if not parent else None,
            "custom_machine_down": int(bool(machine_down) and not parent),
            "custom_down_from": now_datetime() if machine_down and not parent else None})
        doc.insert(ignore_permissions=ignore_permissions)
        if assignees:
            add({"doctype": "Task", "name": doc.name, "assign_to": assignees, "description": title})
        return doc

    root = insert(subject, group=bool(steps), details=description)
    for step in steps:
        insert(step, root.name)
    if procedure:
        procedures.start(root, procedure)
    ops.notify(assignees, _("Work order assigned: {0}").format(subject), "Task", root.name, "Assignment")
    _announce(root, _("created"))
    return root


@frappe.whitelist(methods=["POST"])
def create_work_order(subject, description=None, priority="Medium", category="Corrective", asset=None,
        location=None, assignees=None, due_date=None, steps=None, project=None, procedure=None, equipment=None,
        chat_message=None, machine_down=0):
    """chat_message: the chat message this job comes from; its photos are copied and its thread gets a link."""
    ops.system_user()
    if not frappe.has_permission("Task", "create"):
        frappe.throw(_("You are not permitted to create work orders."), frappe.PermissionError)
    people = ops.active_users(assignees)
    if not ops.manager() and set(people) - {frappe.session.user}:
        frappe.throw(_("Only managers can assign work orders to other people."), frappe.PermissionError)
    if project:
        frappe.get_doc("Project", project).check_permission("read")
    from projectit import chat
    message = chat.message_source(chat_message) if chat_message else None
    doc = create(subject, description, priority, category, asset, location, people, due_date, steps, project,
        procedure=procedure, equipment=equipment, machine_down=cint(machine_down) and bool(asset or equipment))
    if message:
        chat.link_work_order(message, doc)
    return {"name": doc.name}


# What technicians may move their own jobs to. Completing (and reopening or cancelling) is for managers: a
# technician sends a finished job for review instead.
TECH_STATUSES = ("Open", "Working", "Pending Review")


def ready_for_review(doc):
    """The checks completing a job runs, made when a technician sends it for review."""
    missing = procedures.missing_required(doc.name)
    if missing:
        frappe.throw(_("Finish the procedure first: {0} required step(s) still need an answer.").format(missing))
    failures.check_complete(doc, _("sending for review"))
    if doc.get("custom_asset_maintenance_log") and frappe.db.get_value("Asset Maintenance Log",
            doc.custom_asset_maintenance_log, "has_certificate") and not ops.files("Task", doc.name):
        frappe.throw(_("This preventive maintenance task requires a certificate. Attach a photo or file first."))
    check_signoff(doc, _("sending it for review"))


# Customer sign-off ---------------------------------------------------------------------------------------------
# A job done for a customer is signed by them when the work is finished, or the technician says why they could not
# sign (nobody on site, say). A signature step in the job's procedure counts too.

def needs_signoff(doc):
    """Jobs for a customer: the work order's own customer, or its project's."""
    return bool(doc.get("custom_customer")
        or (doc.get("project") and frappe.db.get_value("Project", doc.project, "customer")))


def signoff(doc):
    """The sign-off card on the job page."""
    in_procedure = procedures.signed(doc.name)
    return {"needed": needs_signoff(doc), "signed_by": doc.get("custom_signed_by"),
        "signed_at": doc.get("custom_signed_at"), "signature": doc.get("custom_signature"),
        "reason": doc.get("custom_no_signature_reason"), "in_procedure": in_procedure,
        "done": bool(doc.get("custom_signature") or doc.get("custom_no_signature_reason") or in_procedure)}


def check_signoff(doc, doing):
    if needs_signoff(doc) and not signoff(doc)["done"]:
        frappe.throw(_("Get the customer's signature before {0}, or say why they could not sign.").format(doing))


@frappe.whitelist(methods=["POST"])
@idempotent
def sign_off(name, signed_by=None, signature=None, reason=None):
    """Record the customer's signature (a PNG, base64) and name, or `reason` why they could not sign."""
    doc = _work_order(name, write=True)
    if doc.status in ("Completed", "Cancelled"):
        frappe.throw(_("This job is closed."))
    if signature:
        signed_by = ops.text(signed_by, "the name of the person signing", 140)
        file = ops.save_photo("Task", doc.name, signature, "signature")
        doc.update({"custom_signature": file.file_url, "custom_signed_by": signed_by,
            "custom_signed_at": now_datetime(), "custom_no_signature_reason": None})
        note = _("{0} signed off the job.").format(signed_by)
    else:
        reason = ops.text(reason, "why the customer could not sign", 500)
        doc.update({"custom_signature": None, "custom_signed_by": None, "custom_signed_at": None,
            "custom_no_signature_reason": reason})
        note = _("Not signed by the customer: {0}").format(reason)
    doc.save()
    doc.add_comment("Info", escape(note))
    return get_work_order(doc.name)


@frappe.whitelist(methods=["POST"])
def update_work_order(name, modified, status=None, priority=None, due_date=None, assignees=None, review=None,
        reason=None, notify=None):
    """Change a job. `review=1` with Pending Review sends it for a manager to check; a manager moving a job under
    review back to work sends it back (with an optional `reason` for the technician). Putting a job on hold
    (Pending Review without review) needs a `reason`; the people in `notify` get it as a chat message."""
    from frappe.desk.form.assign_to import add, remove
    doc = _work_order(name, write=True)
    manager = ops.manager()
    if str(doc.modified) != str(modified):
        frappe.throw(_("This work order changed. Refresh it before saving."))
    was_review = cint(doc.get("custom_review_requested"))
    sent_back = False
    hold = None
    if status and (status != doc.status or (status == "Pending Review" and cint(review) != was_review)):
        if _workflow():
            frappe.throw(_("Tasks use an ERPNext Workflow. Use its workflow actions in Desk."))
        if status not in STATUSES or (not manager and (status not in TECH_STATUSES or doc.status in ("Completed", "Cancelled"))):
            frappe.throw(_("A manager completes the job. Send it for review when you are done.")
                if status == "Completed" else _("This status change is not allowed."), frappe.PermissionError)
        review_now = status == "Pending Review" and cint(review)
        if review_now and not was_review:
            ready_for_review(doc)
        if status == "Completed":
            check_signoff(doc, _("completing it"))
        if status == "Pending Review" and not review_now:
            hold = hold_details(reason, notify)
            doc.custom_hold_reason = hold["reason"]
        sent_back = bool(was_review and manager and status in ("Open", "Working"))
        doc.status = status
        doc.custom_review_requested = 1 if review_now else 0
    if priority and not manager:
        frappe.throw(_("Only managers can change the priority."), frappe.PermissionError)
    if priority:
        if priority not in PRIORITIES:
            frappe.throw(_("Invalid priority."))
        doc.priority = priority
    if due_date:
        doc.exp_end_date = getdate(due_date)
    wanted = current = None
    if assignees is not None and contractors.is_contractor():
        frappe.throw(_("Choose your crew in the job's Crew section."), frappe.PermissionError)
    if assignees is not None:
        wanted = set(ops.active_users(assignees))
        current = set(_assignees([doc.name])[doc.name])
        if not manager and (current - wanted or not wanted - current <= _team()):
            frappe.throw(_("You can add people from the team to your job. Ask a manager to take someone off it."),
                frappe.PermissionError)
    doc.save()  # Native dependency/group validation, progress, audit and ToDo closure.
    if wanted is not None:
        if wanted - current:
            # The caller's right to add these people was checked above.
            _assign(doc, sorted(wanted - current))
            ops.notify(wanted - current, _("Work order assigned: {0}").format(doc.subject), "Task", doc.name,
                "Assignment")
        for user in current - wanted:
            remove("Task", doc.name, user)
    if doc.custom_review_requested and not was_review:
        from projectit.meters import _managers
        ops.notify(_managers(), _("Ready for review: {0}").format(doc.subject), "Task", doc.name)
        doc.add_comment("Info", escape(_("{0} sent the job for review.").format(frappe.utils.get_fullname())))
    if sent_back:
        note = ops.text(reason, "the reason", 1000, required=False)
        doc.add_comment("Comment", escape(_("Sent back: {0}").format(note) if note else _("Sent back for more work.")))
        ops.notify(_assignees([doc.name])[doc.name], _("Sent back: {0}").format(doc.subject), "Task", doc.name)
    if hold:
        tell_hold(doc, hold, "work-order")
    return get_work_order(doc.name)


def hold_details(reason, notify):
    """A hold's reason (required) and the staff to tell (optional), checked before anything is saved."""
    reason = ops.text(reason, "why it is on hold", 1000)
    people = [u for u in ops.active_users(notify) if u != frappe.session.user]
    if people and contractors.is_contractor():
        frappe.throw(_("Tell the office about the hold in the job's updates instead."), frappe.PermissionError)
    return {"reason": reason, "notify": people}


def tell_hold(doc, hold, kind):
    """After a work order or task went on hold: note why on it, and message the people chosen in chat."""
    doc.add_comment("Comment", escape(_("On hold: {0}").format(hold["reason"])))
    if hold["notify"]:
        from projectit.chat import send_direct
        message = _("⏸ Put [[{0}:{1}]] on hold: {2}").format(kind, doc.name, hold["reason"])
        for user in hold["notify"]:
            send_direct(user, message)


def _assign(doc, users):
    """Assign people to a job the caller was already authorised to change (ERPNext's own check would also ask for
    share rights, which technicians do not have)."""
    from frappe.desk.form import assign_to
    args = {"doctype": "Task", "name": doc.name, "assign_to": list(users), "description": doc.subject}
    adder = getattr(assign_to, "_add", None)
    return adder(args, ignore_permissions=True) if adder else assign_to.add(args)


def _team():
    """Active staff who use Techy Ops or Techy Work (which lists their jobs): the people a technician may add to
    their job."""
    from projectit import api
    users = frappe.get_all("User", filters={"enabled": 1, "user_type": "System User"}, pluck="name")
    return {u for u in users if u not in ("Administrator", "Guest")
        and (api.has_app("Ops", u) or api.has_app("WorkIT", u))}


@frappe.whitelist(methods=["POST"])
def take_work_order(name):
    """Pick up an open work order nobody is assigned to."""
    ops.system_user()
    doc = frappe.get_doc("Task", name, for_update=True)
    doc.check_permission("read")
    if not doc.custom_work_order or not permissions.is_available(doc):
        frappe.throw(_("Someone has already taken this job, or it is no longer open."))
    if not frappe.has_permission("Task", "write"):
        frappe.throw(_("You cannot take jobs."), frappe.PermissionError)
    _assign(doc, [frappe.session.user])
    doc.add_comment("Info", escape(_("{0} took the job.").format(frappe.utils.get_fullname())))
    return get_work_order(doc.name)


@frappe.whitelist(methods=["POST"])
def toggle_step(name, step, done):
    parent = _work_order(name, write=True)
    child = frappe.get_doc("Task", step, for_update=True)
    if child.parent_task != parent.name:
        frappe.throw(_("This step does not belong to the work order."))
    child.check_permission("write")
    child.status = "Completed" if cint(done) else "Open"
    child.save()
    if parent.status == "Open" and cint(done):
        parent.reload()
        parent.status = "Working"
        parent.save()
    return get_work_order(parent.name)


@frappe.whitelist(methods=["POST"])
@idempotent
def add_comment(name, content):
    doc = _work_order(name, write=True)
    content = ops.text(content, "a comment", 4000)
    doc.add_comment("Comment", escape(content))
    people = set(_assignees([doc.name])[doc.name]) | {doc.owner}
    mentioned = ops.mentions(content)
    ops.notify(mentioned, _("{0} mentioned you on {1}").format(frappe.utils.get_fullname(), doc.subject),
        "Task", doc.name, "Mention")
    ops.push(people | set(mentioned), "techy_work_order", {"name": doc.name})
    return get_work_order(doc.name)


@frappe.whitelist(methods=["POST"])
@idempotent
def attach_photo(name, content):
    doc = _work_order(name, write=True)
    ops.save_photo("Task", doc.name, content, "work-order")
    return get_work_order(doc.name)


@frappe.whitelist()
def options():
    ops.system_user()
    # All open projects (no cap: the pickers search them on the phone), with the customer to search by.
    projects = frappe.get_list("Project", filters={"status": "Open"}, fields=["name", "project_name", "customer"],
        order_by="project_name asc", limit_page_length=0)
    locations = frappe.get_all("Location", fields=["name", "location_name", "parent_location"],
        order_by="name asc", limit_page_length=500)
    return {"projects": projects, "locations": locations, "priorities": PRIORITIES, "categories": CATEGORIES,
        "statuses": STATUSES, "manager": ops.manager(), "can_create": bool(frappe.has_permission("Task", "create"))}


@frappe.whitelist()
def summary():
    """Counts for the dashboard header; scoped like list_work_orders(scope='mine') for technicians."""
    ops.system_user()
    filters = {"custom_work_order": 1, "is_template": 0, "status": ["not in", ["Completed", "Cancelled"]]}
    or_filters = None if ops.manager() else {"name": ["in", _mine() or [""]], "owner": frappe.session.user}
    rows = frappe.get_list("Task", filters=filters, or_filters=or_filters, fields=["status", "priority",
        "exp_end_date", "custom_review_requested"], limit_page_length=0)
    today = getdate(nowdate())
    return {"open": len(rows),
        "overdue": sum(1 for r in rows if r.status == "Overdue" or (r.exp_end_date and getdate(r.exp_end_date) < today)),
        "due_today": sum(1 for r in rows if r.exp_end_date and getdate(r.exp_end_date) == today),
        "urgent": sum(1 for r in rows if r.priority in ("High", "Urgent")),
        "by_status": {s: sum(1 for r in rows if r.status == s) for s in ("Open", "Overdue", "Working", "Pending Review")},
        "review": sum(1 for r in rows if r.status == "Pending Review" and cint(r.custom_review_requested))}


def _announce(doc, verb):
    """Post work order activity into chat channels linked to the work order's project."""
    if not doc.project:
        return
    from projectit.chat import post_system_message
    for channel in frappe.get_all("Techy Channel", filters={"project": doc.project, "archived": 0}, pluck="name"):
        post_system_message(channel, _("Work order #{0} {1}: {2}").format(doc.name, verb, doc.subject))


# Document events ---------------------------------------------------------------------------------------------

FINISHED = ("Pending Review", "Completed")


def on_hold(doc):
    """On hold is Pending Review without a review request (Techy shows it as "On hold")."""
    return bool(doc) and doc.get("status") == "Pending Review" and not cint(doc.get("custom_review_requested"))


def _clear_hold_reason(doc):
    """A job or task that is no longer on hold has no hold reason."""
    if doc.get("custom_hold_reason") and not on_hold(doc):
        doc.custom_hold_reason = None


def _stamp_times(doc):
    """Record when a job was first started and when it was completed, for the reports."""
    if not doc.get("custom_work_order") or not doc.has_value_changed("status"):
        return
    if doc.status in ("Working", "Pending Review", "Completed") and not doc.get("custom_started_at"):
        doc.custom_started_at = now_datetime()
    doc.custom_completed_at = now_datetime() if doc.status == "Completed" else None
    # A job a manager sends back from review, or reopens after completion: the technician scorecard counts it.
    # A technician resuming their own job on hold, or taking back their own review request, does not.
    before = doc.get_doc_before_save() if callable(getattr(doc, "get_doc_before_save", None)) else None
    if before and doc.status not in FINISHED + ("Cancelled",) and (before.status == "Completed"
            or (before.status == "Pending Review" and cint(before.get("custom_review_requested")) and ops.manager())):
        doc.custom_sent_back = cint(doc.get("custom_sent_back")) + 1
    if doc.status != "Pending Review":
        doc.custom_review_requested = 0


# Fields that set what is billed or paid, or record a manager's or customer's decision. Only managers change them
# outside Techy's own screens (which check who may do what themselves).
GUARDED_FIELDS = ("custom_work_order", "custom_customer", "custom_service_contract", "custom_labour_billing",
    "custom_labour_mode", "custom_labour_hours", "custom_labour_rate", "custom_flat_fee", "custom_sales_invoice",
    "custom_review_requested", "custom_sent_back", "custom_rating", "custom_rating_comment", "custom_rated_on",
    "custom_rating_key", "custom_sla_contract", "custom_respond_by", "custom_fix_by", "custom_contractor",
    "custom_contractor_state", "custom_contractor_purchases", "custom_started_at", "custom_completed_at",
    "custom_signed_by", "custom_signed_at", "custom_signature", "custom_no_signature_reason")


def _from_techy_screen():
    """Whether this save comes from one of Techy's own endpoints, or from no web request at all (scheduler, jobs,
    console). Desk saves and the REST API (/api/resource, frappe.client) are neither. Frappe runs form_dict.cmd ahead
    of the URL path, so cmd decides when it is set."""
    request = getattr(frappe.local, "request", None)
    if not request:
        return True
    cmd = str((getattr(frappe.local, "form_dict", None) or {}).get("cmd") or "")
    if cmd:
        return cmd.startswith("projectit.")
    path = str(getattr(request, "path", "") or "")
    return path.startswith(("/api/method/projectit.", "/api/v2/method/projectit."))


def _plain(field, value):
    """A value to compare: a form sends dates as text and numbers as text or 0, the database returns objects."""
    if value in (None, ""):
        return None
    if field.endswith(("_at", "_on", "_by")) and field != "custom_on_way_by":
        return get_datetime(value).replace(microsecond=0)
    if field in ("custom_labour_hours", "custom_labour_rate", "custom_flat_fee", "custom_rating", "custom_sent_back",
            "custom_review_requested", "custom_work_order"):
        return flt(value) or None
    return str(value)


def guard_task(doc):
    """Technicians and contractors may edit their own Tasks in Desk or through the REST API. They must not change
    what is billed or paid, ratings or approvals there, and only managers complete, reopen or cancel a work order
    (completing one approves the contractor's pay and queues it for billing)."""
    if doc.flags.ignore_permissions or frappe.session.user == "Administrator" or ops.manager():
        return
    if frappe.flags.in_install or frappe.flags.in_migrate or frappe.flags.in_patch or frappe.flags.in_import:
        return
    before = None if doc.is_new() else doc.get_doc_before_save()
    work_order = cint(doc.get("custom_work_order")) or cint(before and before.get("custom_work_order"))
    if work_order and doc.status != (before.status if before else "Open") and (
            doc.status in ("Completed", "Cancelled") or (before and before.status in ("Completed", "Cancelled"))):
        frappe.throw(_("A manager completes, reopens or cancels a work order. Send it for review when you are done."),
            frappe.PermissionError)
    if _from_techy_screen():
        return
    changed = [f for f in GUARDED_FIELDS if _plain(f, doc.get(f)) != _plain(f, before.get(f) if before else None)]
    if changed:
        frappe.throw(_("Only a manager can change these fields: {0}").format(", ".join(changed)), frappe.PermissionError)


def validate_task(doc, method=None):
    """Block completing a work order with unanswered required procedure steps, or a PM work order whose
    maintenance task requires a certificate but has no file."""
    guard_task(doc)
    _stamp_times(doc)
    _clear_hold_reason(doc)
    sla.stamp(doc)
    if doc.status != "Completed" or not doc.has_value_changed("status"):
        return
    if doc.get("custom_work_order") and not doc.is_new():
        missing = procedures.missing_required(doc.name)
        if missing:
            frappe.throw(_("Finish the procedure first: {0} required step(s) still need an answer.").format(missing))
        parts.check_open(doc.name)
        failures.on_complete(doc)
    if not doc.get("custom_asset_maintenance_log"):
        return
    if frappe.db.get_value("Asset Maintenance Log", doc.custom_asset_maintenance_log, "has_certificate") \
            and not ops.files("Task", doc.name):
        frappe.throw(_("This preventive maintenance task requires a certificate. Attach a photo or file first."))


def on_task_update(doc, method=None):
    if not doc.get("custom_work_order") or not doc.has_value_changed("status"):
        return
    people = set(_assignees([doc.name])[doc.name]) | {doc.owner}
    ops.push(people, "techy_work_order", {"name": doc.name, "status": doc.status})
    if doc.status in ("Pending Review", "Completed", "Cancelled"):
        # On hold the clocks pause, and start again when the job is resumed.
        timer.stop_all(doc, pause=on_hold(doc))
    elif doc.status == "Working" and on_hold(doc.get_doc_before_save()):
        timer.resume_paused(doc)
    else:
        timer.clear_paused(doc.name)
    if doc.status != "Completed":
        return
    if doc.custom_asset_maintenance_log:
        from projectit.maintenance import complete_log
        complete_log(doc)
    if doc.get("custom_equipment") and doc.custom_work_category == "Installation":
        installed.complete_installation(doc)
    ratings.on_completed(doc)
    service_report.on_completed(doc)
    if doc.custom_work_request:
        request = frappe.get_doc("Issue", doc.custom_work_request)
        if request.status not in ("Resolved", "Closed"):
            request.status = "Resolved"
            request.flags.ignore_permissions = True
            request.save()
        request.add_comment("Info", escape(_("Work order {0} was completed.").format(doc.name)))
        requester = frappe.db.get_value("User", {"name": request.raised_by, "enabled": 1})
        ops.notify([requester], _("Your request was completed: {0}").format(request.subject), "Issue", request.name)
    _announce(doc, _("completed"))
