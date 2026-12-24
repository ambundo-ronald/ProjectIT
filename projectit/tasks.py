"""Mobile/Desk access to native ERPNext Tasks, child Tasks and assignments."""
from html import escape, unescape
import base64
import binascii
import io

import frappe
from frappe import _
from frappe.utils import cint, strip_html

FIELDS = ["name", "subject", "project", "parent_task", "is_group", "status", "priority", "exp_end_date", "progress", "modified"]
STATUSES = ("Open", "Working", "Pending Review", "Completed", "Cancelled")
# Taskist (when installed) also files office work as Tasks: payment requests, purchase requests and the like, made
# from ToDo assignments or its process rules. Some copy a project from the document they came from, but they are not
# project work, so Techy's task screens leave them out.
TASKIST_FIELDS = ("taskist_reference_todo", "taskist_process_rule")


def project_tasks(filters):
    """`filters` narrowed to real project tasks: without Taskist's office tasks."""
    meta = frappe.get_meta("Task")
    for field in TASKIST_FIELDS:
        if meta.has_field(field):
            filters[field] = ["is", "not set"]
    return filters


def _manager():
    return frappe.session.user != "Guest" and bool(set(frappe.get_roles()) & {"Projects Manager", "System Manager"})


def _login():
    if frappe.session.user == "Guest":
        frappe.throw(_("Please sign in."), frappe.PermissionError)


def _assigned_names():
    return frappe.get_all("ToDo", filters={"reference_type": "Task", "allocated_to": frappe.session.user,
        "status": ["!=", "Cancelled"]}, pluck="reference_name")


def _allocated_projects():
    from projectit.attendance import _employee
    employee = _employee()
    rows = frappe.db.sql("""SELECT DISTINCT p.project
        FROM `tabProject Allocation and Instrucions` p
        JOIN `tabEmployee Allocation Instruction` e ON e.parent = p.name
        WHERE e.employee = %s AND e.parenttype = 'Project Allocation and Instrucions'
    """, (employee.name,), as_dict=True)
    return [row.project for row in rows]


def _task(name, write=False):
    _login()
    doc = frappe.get_doc("Task", name, for_update=write)
    doc.check_permission("write" if write else "read")
    if not doc.project or doc.is_template:
        frappe.throw(_("Select a project task, not a template."))
    if _manager():
        frappe.get_doc("Project", doc.project).check_permission("read")
    else:
        # Field staff: allocated to the project and assigned the task (they need no access to the whole project).
        if doc.project not in _allocated_projects() or doc.name not in _assigned_names():
            frappe.throw(_("This task must be assigned to you in an allocated project."), frappe.PermissionError)
    return doc


def _project_names(rows):
    """Attach project_name to Task rows for display (labels for projects the rows already reference)."""
    projects = list({r.get("project") for r in rows if r.get("project")})
    names = dict(frappe.get_all("Project", filters={"name": ["in", projects]}, fields=["name", "project_name"],
        as_list=True) or []) if projects else {}
    for row in rows:
        row["project_name"] = names.get(row.get("project"), row.get("project"))
    return rows


def _workflow():
    return frappe.db.get_value("Workflow", {"document_type": "Task", "is_active": 1}, "name")


@frappe.whitelist()
def list_tasks(project=None, start=0, mine=1, page_length=None, status=None):
    """One page of tasks; `status` is "open", "done" or all. Counts for each cover every page."""
    _login()
    filters = {"is_template": 0, "project": ["is", "set"]}
    if project:
        frappe.get_doc("Project", project).check_permission("read")
        filters["project"] = project
    if not _manager():
        projects = _allocated_projects()
        if project and project not in projects:
            frappe.throw(_("You are not allocated to this project."), frappe.PermissionError)
        if not project:
            filters["project"] = ["in", projects or [""]]
    if cint(mine) or not _manager():
        filters["name"] = ["in", _assigned_names() or [""]]
    if not _manager() and frappe.get_meta("Task").has_field("custom_work_order"):
        # Field staff open their work orders from Techy Work's Jobs (or Techy Ops), whose rules they follow.
        filters["custom_work_order"] = 0
    project_tasks(filters)
    start = max(0, cint(start))
    size = cint(page_length) if cint(page_length) in (25, 50, 100) else 50
    # Count what the user may see, then read just this page (both through get_list permissions).
    light = frappe.get_list("Task", filters=filters, fields=["name", "status"], order_by="modified desc",
        limit_page_length=0)
    closed = ("Completed", "Cancelled")
    counts = {"open": sum(1 for r in light if r["status"] not in closed),
        "done": sum(1 for r in light if r["status"] == "Completed"), "all": len(light)}
    if status == "open":
        light = [r for r in light if r["status"] not in closed]
    elif status == "done":
        light = [r for r in light if r["status"] == "Completed"]
    names = [r["name"] for r in light]
    total, page = len(names), names[start:start + size]
    rows = frappe.get_list("Task", filters={"name": ["in", page]}, fields=FIELDS, limit_page_length=0) if page else []
    rows.sort(key=lambda r: page.index(r["name"]))
    return {"tasks": _project_names(rows), "total": total, "start": start, "page_length": size, "counts": counts,
        "has_more": start + len(rows) < total, "manager": _manager()}


@frappe.whitelist()
def get_task(name):
    doc = _task(name)
    children_filters = project_tasks({"parent_task": doc.name, "project": doc.project, "is_template": 0})
    if not _manager():
        children_filters["name"] = ["in", _assigned_names() or [""]]
    children = frappe.get_list("Task", filters=children_filters, fields=FIELDS,
        order_by="creation asc", limit_page_length=0)
    # These reads are scoped to a Task whose document permission was checked above.
    comments = frappe.get_all("Comment", filters={"reference_doctype": "Task", "reference_name": doc.name,
        "comment_type": "Comment"}, fields=["name", "content", "comment_by", "creation"],
        order_by="creation desc", limit_page_length=30)
    for comment in comments:
        comment.content = unescape(strip_html(comment.content or ""))
    files = frappe.get_list("File", filters={"attached_to_doctype": "Task", "attached_to_name": doc.name},
        fields=["name", "file_name", "file_url"], limit_page_length=50)
    task = {field: doc.get(field) for field in FIELDS}
    task["project_name"] = frappe.db.get_value("Project", doc.project, "project_name")
    task["hold_reason"] = doc.get("custom_hold_reason")
    return {"task": task, "description": strip_html(doc.description or ""),
        "children": children, "comments": comments, "files": files, "workflow": _workflow(),
        "can_write": frappe.has_permission("Task", "write", doc=doc), "manager": _manager()}


@frappe.whitelist(methods=["POST"])
def update_status(name, status, modified, reason=None, notify=None):
    """Change a task's status. Putting it on hold (Pending Review) needs a `reason`; the people in `notify` get it
    as a chat message."""
    doc = _task(name, write=True)
    if _workflow():
        frappe.throw(_("This task uses an ERPNext Workflow. Use its workflow actions in Desk."))
    if status not in STATUSES or (status == "Cancelled" and not _manager()):
        frappe.throw(_("This status change is not allowed."), frappe.PermissionError)
    if doc.get("custom_work_order"):
        # Work orders have their own rules (only a manager completes one): see projectit.work_orders.
        frappe.throw(_("Change this job from its work order screen."), frappe.PermissionError)
    if str(doc.modified) != str(modified):
        frappe.throw(_("This task changed. Refresh it before saving."))
    hold = None
    if status == "Pending Review" and doc.status != status:
        from projectit.work_orders import hold_details
        hold = hold_details(reason, notify)
    doc.status = status
    if hold:
        doc.custom_hold_reason = hold["reason"]
    doc.save()  # Native dependency/group validation, progress, audit and ToDo closure.
    if hold:
        from projectit.work_orders import tell_hold
        tell_hold(doc, hold, "task")
    return get_task(doc.name)


@frappe.whitelist(methods=["POST"])
def add_comment(name, content):
    doc = _task(name, write=True)
    content = str(content or "").strip()
    if not content or len(content) > 4000:
        frappe.throw(_("Enter a comment of 1 to 4000 characters."))
    doc.add_comment("Comment", escape(content))
    return get_task(doc.name)


@frappe.whitelist(methods=["POST"])
def attach_photo(name, content):
    from PIL import Image
    doc = _task(name, write=True)
    if not isinstance(content, str) or len(content) > 14000000:
        frappe.throw(_("Choose a photo smaller than 10 MB."))
    try:
        data = base64.b64decode(content, validate=True)
        with Image.open(io.BytesIO(data)) as photo:
            if photo.format not in ("JPEG", "PNG"):
                raise ValueError
            extension = "jpg" if photo.format == "JPEG" else "png"
            photo.verify()
    except (ValueError, SyntaxError, binascii.Error, OSError):  # Pillow raises SyntaxError for corrupt images.
        frappe.throw(_("Choose a valid JPEG or PNG photo."))
    frappe.get_doc({"doctype": "File", "file_name": f"task-{frappe.generate_hash(length=12)}.{extension}",
        "content": data, "is_private": 1, "attached_to_doctype": "Task", "attached_to_name": doc.name}).insert()
    return get_task(doc.name)


@frappe.whitelist()
def task_options(project=None):
    _login()
    if not _manager():
        frappe.throw(_("Project manager access is required."), frappe.PermissionError)
    projects = frappe.get_list("Project", filters={"status": "Open"}, fields=["name", "project_name", "customer"],
        order_by="project_name asc", limit_page_length=0)
    people = []
    if project:
        frappe.get_doc("Project", project).check_permission("write")
        people = frappe.db.sql("""SELECT DISTINCT e.user_id, e.employee_name
            FROM `tabEmployee` e JOIN `tabEmployee Allocation Instruction` a ON a.employee = e.name
            JOIN `tabProject Allocation and Instrucions` p ON p.name = a.parent
            JOIN `tabUser` u ON u.name = e.user_id
            WHERE p.project = %s AND e.status = 'Active' AND u.enabled = 1
              AND a.parenttype = 'Project Allocation and Instrucions'
            ORDER BY e.employee_name
        """, (project,), as_dict=True)
    return {"projects": projects, "people": people}


def _steps(value):
    values = frappe.parse_json(value) if isinstance(value, str) else value
    if not isinstance(values, list) or len(values) > 50:
        frappe.throw(_("Provide at most 50 checklist steps."))
    result = []
    for value in values:
        if not isinstance(value, str) or not value.strip() or len(value.strip()) > 140:
            frappe.throw(_("Each step needs a title of 1 to 140 characters."))
        result.append(value.strip())
    return result


@frappe.whitelist(methods=["POST"])
def create_task(project, subject, assignee, steps=None, parent_task=None, due_date=None, priority="Medium"):
    from frappe.desk.form.assign_to import add
    options = task_options(project)  # Manager role AND project write permission.
    if assignee not in [person.user_id for person in options["people"]]:
        frappe.throw(_("Assign to an active user allocated to this project."), frappe.PermissionError)
    if not isinstance(subject, str) or not subject.strip() or len(subject.strip()) > 140:
        frappe.throw(_("Enter a task title of 1 to 140 characters."))
    if priority not in ("Low", "Medium", "High", "Urgent"):
        frappe.throw(_("Invalid task priority."))
    if frappe.get_doc("Project", project).status != "Open":
        frappe.throw(_("The project must be open."))
    steps = _steps(steps or [])
    if parent_task:
        parent = _task(parent_task, write=True)
        if parent.project != project or not parent.is_group or parent.status in ("Completed", "Cancelled"):
            frappe.throw(_("Choose an open group task in the same project."))
    def insert(title, parent=None, group=False):
        doc = frappe.get_doc({"doctype": "Task", "subject": title, "project": project,
            "parent_task": parent, "is_group": int(group), "priority": priority,
            "exp_end_date": due_date or None, "status": "Open"})
        doc.insert()
        add({"doctype": "Task", "name": doc.name, "assign_to": [assignee], "description": title})
        return doc
    root = insert(subject.strip(), parent_task, bool(steps))
    for step in steps:
        insert(step, root.name)
    return {"name": root.name}


@frappe.whitelist()
def work_tasks(project):
    _login()
    if project not in _allocated_projects():
        frappe.throw(_("You are not allocated to this project."), frappe.PermissionError)
    frappe.get_doc("Project", project).check_permission("read")
    return frappe.get_list("Task", filters=project_tasks({"project": project, "is_group": 0, "is_template": 0,
        "name": ["in", _assigned_names() or [""]], "status": ["not in", ["Completed", "Cancelled"]]}),
        fields=["name", "subject"], order_by="subject asc", limit_page_length=0)
