"""Clearance file transfer workflow — ported from Thosmamis TransferService."""

from django.db import transaction
from django.db.models import Q

from apps.accounts.models import Membership
from apps.clearance.models import ClearanceFile, FileTransfer
from apps.departments.models import Department, DepartmentAssignment


def user_department(user):
    try:
        return user.department_assignment.department
    except Exception:
        return None


def dept_category(dept) -> str:
    return (getattr(dept, "category", "") or "").strip().lower()


def dept_name_lower(dept) -> str:
    return (getattr(dept, "name", "") or "").strip().lower()


class TransferService:
    @staticmethod
    def get_last_transfer(file: ClearanceFile) -> FileTransfer | None:
        return file.transfers.order_by("-created_at").first()

    @classmethod
    def last_is_rejection_return(cls, file: ClearanceFile) -> bool:
        """True when the current last step is a staff rejection (or the Sent/Received
        return created after reject). Reject mutates the inbound transfer to Rejected
        then creates a return transfer whose description is prefixed with ``Rejected:``.
        """
        last = cls.get_last_transfer(file)
        if not last:
            return False
        if last.transfer_type == "Rejected":
            return True
        return (last.description or "").lstrip().startswith("Rejected:")

    @classmethod
    def ops_hod_ready_to_forward_to_finance(cls, file: ClearanceFile, user, tenant) -> bool:
        """Operations HOD has accepted work submitted by Operations staff."""
        if not cls.user_is_operations_hod(user, tenant):
            return False
        last = cls.get_last_transfer(file)
        if not last or last.transfer_type != "Received":
            return False
        if cls.last_is_rejection_return(file):
            return False
        from_dept = last.from_department
        if not from_dept:
            return False
        cat = dept_category(from_dept)
        name = dept_name_lower(from_dept)
        return cat == "operations" or "operation" in name

    @staticmethod
    def get_current_holder(file: ClearanceFile):
        last = TransferService.get_last_transfer(file)
        if last and last.to_user_id:
            return last.to_user
        return file.assigned_to

    @classmethod
    def file_history_touches_ops_or_finance(cls, file: ClearanceFile) -> bool:
        for t in file.transfers.select_related("to_department", "from_department"):
            for d in (t.to_department, t.from_department):
                if not d:
                    continue
                cat = dept_category(d)
                if cat in ("operations", "finance"):
                    return True
                name = dept_name_lower(d)
                if "operation" in name or "finance" in name:
                    return True
        return False

    @staticmethod
    def user_is_finance_hod(user, tenant) -> bool:
        if not user.is_hod(tenant):
            return False
        dept = user_department(user)
        return bool(dept and (dept_category(dept) == "finance" or "finance" in dept_name_lower(dept)))

    @staticmethod
    def user_is_declaration_hod(user, tenant) -> bool:
        from apps.clearance.permissions import is_declaration_hod
        return is_declaration_hod(user, tenant)

    @classmethod
    def user_may_start_declaration_flow(cls, user, tenant) -> bool:
        """Owner/admin or Declaration HOD may start a new file (pre-first-transfer)."""
        if not user or not user.is_authenticated:
            return False
        if getattr(user, "is_platform_admin", False):
            return True
        from apps.clearance.permissions import is_owner_or_admin
        return is_owner_or_admin(user, tenant) or cls.user_is_declaration_hod(user, tenant)

    @staticmethod
    def user_is_operations_hod(user, tenant) -> bool:
        if not user.is_hod(tenant):
            return False
        dept = user_department(user)
        return bool(dept and (dept_category(dept) == "operations" or "operation" in dept_name_lower(dept)))

    @classmethod
    def get_workflow_policy(cls, file: ClearanceFile) -> dict:
        ft = getattr(file, "file_type", None)
        skip_operations = bool(getattr(ft, "skip_operations_stage", False))
        direct_to_finance = bool(getattr(ft, "direct_to_finance_from_declaration", False))
        next_lane = "finance" if (skip_operations or direct_to_finance) else "operations"
        return {
            "skip_operations": bool(skip_operations or direct_to_finance),
            "next_lane_from_declaration": next_lane,
        }

    @classmethod
    def get_department_for_lane(cls, lane: str) -> Department | None:
        lane = (lane or "").strip().lower()
        if lane == "declaration":
            return Department.internal.filter(
                Q(category="declaration") | Q(name__icontains="declaration")
            ).order_by("name").first()
        if lane in ("operation", "operations"):
            return Department.internal.filter(
                Q(category="operations") | Q(name__icontains="operation")
            ).order_by("name").first()
        if lane == "finance":
            return Department.internal.filter(
                Q(category="finance") | Q(name__icontains="finance")
            ).order_by("name").first()
        return None

    @classmethod
    def get_hods_for_department(cls, department: Department, tenant) -> list:
        if not department:
            return []
        user_ids = DepartmentAssignment.objects.filter(department=department).values_list("user_id", flat=True)
        memberships = Membership.objects.filter(
            tenant=tenant, status="active", archetype="hod", user_id__in=user_ids,
        ).select_related("user")
        return [m.user for m in memberships]

    @classmethod
    def get_staff_for_department(cls, department: Department, tenant) -> list:
        if not department:
            return []
        user_ids = DepartmentAssignment.objects.filter(department=department).values_list("user_id", flat=True)
        memberships = Membership.objects.filter(
            tenant=tenant, status="active", user_id__in=user_ids,
        ).exclude(archetype="hod").select_related("user")
        return [m.user for m in memberships]

    @classmethod
    def get_submit_department(cls, file: ClearanceFile, user) -> Department | None:
        last_transfer = cls.get_last_transfer(file)
        if last_transfer and last_transfer.to_user_id == user.id:
            if last_transfer.to_department:
                return last_transfer.to_department
            if last_transfer.from_department:
                return last_transfer.from_department
        return user_department(user)

    @classmethod
    def _status_on_receive(cls, to_user, to_department, tenant) -> str:
        if not to_user:
            return "Assigned"
        if tenant and not to_user.is_hod(tenant):
            return "Assigned"
        if not to_department:
            return "Pending"
        cat = dept_category(to_department)
        if cat == "declaration":
            return "Not Assigned"
        if cat == "operations" or "operation" in dept_name_lower(to_department):
            return "Pending"
        if cat == "finance" or "finance" in dept_name_lower(to_department):
            return "Pending_under_finance"
        return "Pending"

    @classmethod
    def _sync_file(cls, file: ClearanceFile, *, file_status: str, assigned_to):
        file.file_status = file_status
        file.assigned_to = assigned_to
        file.save(update_fields=["file_status", "assigned_to", "updated_at"])

    @classmethod
    @transaction.atomic
    def create_transfer(
        cls,
        file: ClearanceFile,
        from_user,
        to_user,
        to_department: Department | None,
        *,
        transfer_type: str = "Sent",
        description: str | None = None,
        tenant=None,
    ) -> FileTransfer:
        from_dept = user_department(from_user)
        last_transfer = cls.get_last_transfer(file)
        if (
            last_transfer
            and last_transfer.to_user_id == from_user.id
            and last_transfer.to_department_id is not None
        ):
            from_dept = last_transfer.to_department

        transfer = FileTransfer.objects.create(
            file=file,
            from_user=from_user,
            to_user=to_user,
            from_department=from_dept,
            to_department=to_department,
            transfer_type=transfer_type,
            description=description or "",
        )

        if transfer_type in ("Sent", "Rejected", "Reassigned"):
            file_status = "Sent"
        elif transfer_type == "Submitted":
            file_status = "Submitted"
        elif transfer_type == "Received":
            file_status = cls._status_on_receive(to_user, to_department, tenant)
        else:
            file_status = transfer_type

        cls._sync_file(file, file_status=file_status, assigned_to=to_user)
        cls._notify_transfer(file, from_user, to_user, transfer_type)
        return transfer

    @classmethod
    def accept_transfer(cls, transfer: FileTransfer, user, tenant) -> FileTransfer:
        if transfer.to_user_id != user.id:
            raise ValueError("Only the assigned recipient can accept this transfer")
        if transfer.transfer_type not in ("Sent", "Submitted"):
            raise ValueError("This transfer is not pending acceptance")

        transfer.transfer_type = "Received"
        transfer.save(update_fields=["transfer_type", "updated_at"])

        file_status = cls._status_on_receive(user, transfer.to_department, tenant)
        cls._sync_file(transfer.file, file_status=file_status, assigned_to=user)
        if transfer.from_user_id and transfer.from_user_id != user.id:
            cls._notify(
                transfer.from_user,
                f"{transfer.file.file_number} accepted",
                f"{user.display_name} accepted the transfer.",
                transfer.file,
            )
        return transfer

    @classmethod
    @transaction.atomic
    def reject_transfer(cls, transfer: FileTransfer, user, reason: str, tenant) -> FileTransfer:
        if transfer.to_user_id != user.id:
            raise ValueError("Only the assigned recipient can reject this transfer")
        if transfer.transfer_type not in ("Sent", "Submitted"):
            raise ValueError("This transfer is not pending acceptance")

        transfer.transfer_type = "Rejected"
        transfer.description = reason
        transfer.save(update_fields=["transfer_type", "description", "updated_at"])

        return cls.create_transfer(
            file=transfer.file,
            from_user=user,
            to_user=transfer.from_user,
            to_department=transfer.from_department,
            transfer_type="Sent",
            description=f"Rejected: {reason}",
            tenant=tenant,
        )

    @classmethod
    def submit_to_hod(cls, file: ClearanceFile, user, tenant, selected_hod_user_id=None) -> FileTransfer:
        holder = cls.get_current_holder(file)
        if holder != user:
            raise ValueError("Only the current file holder can submit the file")

        submit_department = cls.get_submit_department(file, user)
        if not submit_department:
            raise ValueError("User must have a department to submit")

        hod = None
        if selected_hod_user_id:
            hod = cls.get_hods_for_department(submit_department, tenant)
            hod = next((h for h in hod if str(h.id) == str(selected_hod_user_id)), None)
            if not hod:
                raise ValueError("Selected HOD is invalid for this workflow department")
        else:
            hods = cls.get_hods_for_department(submit_department, tenant)
            hod = hods[0] if hods else None
        if not hod:
            raise ValueError(f"No HOD configured for department {submit_department.name}")

        return cls.create_transfer(
            file=file,
            from_user=user,
            to_user=hod,
            to_department=submit_department,
            transfer_type="Submitted",
            tenant=tenant,
        )

    @classmethod
    def get_transfer_candidates(cls, file: ClearanceFile, user, tenant) -> list[dict]:
        """Eligible recipients for the current user's transfer action."""
        last = cls.get_last_transfer(file)
        policy = cls.get_workflow_policy(file)
        users: list = []

        def pack(u, dept=None):
            d = dept or user_department(u)
            return {
                "user_id": str(u.id),
                "email": u.email,
                "display_name": u.display_name or u.email,
                "is_hod": u.is_hod(tenant),
                "department_id": str(d.id) if d else None,
                "department_name": d.name if d else None,
                "department_category": dept_category(d) if d else None,
            }

        rejection_return = cls.last_is_rejection_return(file)

        if cls.user_may_start_declaration_flow(user, tenant) and last is None:
            decl = cls.get_department_for_lane("declaration") or user_department(user)
            users = cls.get_staff_for_department(decl, tenant) if decl else []

        elif cls.user_is_declaration_hod(user, tenant) and last and rejection_return:
            decl = cls.get_department_for_lane("declaration") or user_department(user)
            users.extend(cls.get_staff_for_department(decl, tenant) if decl else [])
            if not policy.get("skip_operations"):
                ops = cls.get_department_for_lane("operations")
                users.extend(cls.get_hods_for_department(ops, tenant) if ops else [])
            else:
                fin = cls.get_department_for_lane("finance")
                users.extend(cls.get_hods_for_department(fin, tenant) if fin else [])

        elif cls.user_is_declaration_hod(user, tenant) and last:
            if policy.get("skip_operations"):
                fin = cls.get_department_for_lane("finance")
                users = cls.get_hods_for_department(fin, tenant) if fin else []
            else:
                ops = cls.get_department_for_lane("operations")
                users = cls.get_hods_for_department(ops, tenant) if ops else []

        elif cls.user_is_operations_hod(user, tenant):
            if rejection_return:
                ops = cls.get_department_for_lane("operations") or user_department(user)
                users.extend(cls.get_staff_for_department(ops, tenant) if ops else [])
                fin = cls.get_department_for_lane("finance")
                users.extend(cls.get_hods_for_department(fin, tenant) if fin else [])
            elif cls.ops_hod_ready_to_forward_to_finance(file, user, tenant):
                fin = cls.get_department_for_lane("finance")
                users = cls.get_hods_for_department(fin, tenant) if fin else []
            else:
                ops = cls.get_department_for_lane("operations") or user_department(user)
                users = cls.get_staff_for_department(ops, tenant) if ops else []

        elif cls.user_is_finance_hod(user, tenant) and cls.file_history_touches_ops_or_finance(file):
            fin = cls.get_department_for_lane("finance") or user_department(user)
            ops = cls.get_department_for_lane("operations")
            users = cls.get_staff_for_department(fin, tenant) if fin else []
            if ops:
                users.extend(cls.get_staff_for_department(ops, tenant))

        elif user.is_hod(tenant) and cls.get_current_holder(file) == user:
            lane_dept = user_department(user)
            if last and last.to_department:
                lane_dept = last.to_department
            users = cls.get_staff_for_department(lane_dept, tenant) if lane_dept else []

        seen = set()
        out = []
        for u in users:
            if u.id in seen:
                continue
            seen.add(u.id)
            out.append(pack(u))
        return out

    @classmethod
    def get_action_permissions(cls, file: ClearanceFile, user, tenant) -> dict:
        if not user or not user.is_authenticated:
            return cls._empty_permissions()

        last = cls.get_last_transfer(file)
        pending_transfer_id = (
            str(last.id)
            if last and last.transfer_type in ("Sent", "Submitted") and last.to_user_id
            else None
        )
        holder = cls.get_current_holder(file)
        current_holder_id = str(holder.id) if holder else None
        is_current_holder = bool(holder and holder.id == user.id)
        can_accept_reject = bool(
            pending_transfer_id and last and last.to_user_id == user.id
        )

        can_initial_declaration_hod = bool(last is None and cls.user_may_start_declaration_flow(user, tenant))
        downstream_open = cls.file_history_touches_ops_or_finance(file)
        is_finance_hod = cls.user_is_finance_hod(user, tenant)

        can_transfer = bool(
            ((is_current_holder and user.is_hod(tenant)) or can_initial_declaration_hod)
            and not can_accept_reject
        )
        if can_transfer and is_finance_hod and not downstream_open:
            can_transfer = False

        can_submit_to_hod = bool(is_current_holder and not can_accept_reject and not user.is_hod(tenant))
        can_update_status = bool((is_current_holder or can_initial_declaration_hod) and not can_accept_reject)
        if can_update_status and is_finance_hod and not downstream_open:
            can_update_status = False

        can_edit_file = bool(last is None and cls.user_may_edit_clearance_metadata(user, tenant))

        return {
            "can_accept_reject": can_accept_reject,
            "can_transfer": can_transfer,
            "can_submit_to_hod": can_submit_to_hod,
            "can_update_status": can_update_status,
            "can_edit_file": can_edit_file,
            "pending_transfer_id": pending_transfer_id,
            "current_holder_id": current_holder_id,
        }

    @staticmethod
    def _empty_permissions():
        return {
            "can_accept_reject": False,
            "can_transfer": False,
            "can_submit_to_hod": False,
            "can_update_status": False,
            "can_edit_file": False,
            "pending_transfer_id": None,
            "current_holder_id": None,
        }

    @classmethod
    def get_submit_hod_candidates(cls, file: ClearanceFile, user, tenant) -> list[dict]:
        dept = cls.get_submit_department(file, user)
        if not dept:
            return []
        return [
            {
                "user_id": str(h.id),
                "email": h.email,
                "display_name": h.display_name or h.email,
            }
            for h in cls.get_hods_for_department(dept, tenant)
        ]

    @classmethod
    def infer_status_department_type(cls, file: ClearanceFile, user, tenant) -> str:
        """Map current workflow lane to catalog department_type."""
        last = cls.get_last_transfer(file)
        dept = None
        if last and cls.get_current_holder(file) == user and last.to_department:
            dept = last.to_department
        if not dept:
            dept = user_department(user)
        if not dept:
            return "Declaration"
        cat = dept_category(dept)
        name = dept_name_lower(dept)
        if cat == "declaration" or "declaration" in name:
            return "Declaration"
        if cat == "operations" or "operation" in name:
            return "Operation"
        if cat == "finance" or "finance" in name:
            return "Finance"
        if "secretary" in name or cat == "administration":
            return "Secretary"
        return "Declaration"

    @classmethod
    def user_is_declaration_staff(cls, user, tenant) -> bool:
        if not user or not user.is_authenticated:
            return False
        if user.is_hod(tenant):
            return False
        dept = user_department(user)
        return bool(dept and (dept_category(dept) == "declaration" or "declaration" in dept_name_lower(dept)))

    @classmethod
    def user_may_edit_clearance_metadata(cls, user, tenant) -> bool:
        """Declaration-lane edit before the first transfer (Thosmamis parity)."""
        if not user or not user.is_authenticated:
            return False
        if getattr(user, "is_platform_admin", False):
            return True
        from apps.clearance.permissions import is_owner_or_admin
        if is_owner_or_admin(user, tenant):
            return True
        if cls.user_is_declaration_hod(user, tenant):
            return True
        if user.is_hod(tenant):
            return False
        return cls.user_is_declaration_staff(user, tenant)

    @classmethod
    def _notify(cls, user, title: str, body: str, file: ClearanceFile):
        if not user:
            return
        try:
            from apps.notifications.services import notify
            notify(user, title=title, body=body, link=f"/clearance/{file.id}")
        except Exception:
            pass

    @classmethod
    def _notify_transfer(cls, file: ClearanceFile, from_user, to_user, transfer_type: str):
        if not to_user or (from_user and to_user.id == from_user.id):
            return
        verb = {
            "Sent": "transferred to you",
            "Submitted": "submitted to you",
            "Rejected": "returned to you",
            "Reassigned": "reassigned to you",
            "Received": "is now with you",
        }.get(transfer_type, "updated")
        sender = from_user.display_name if from_user else "System"
        cls._notify(
            to_user,
            f"{file.file_number} {verb}",
            f"{sender} {verb.replace('to you', '').strip()} {file.file_number}.".replace("  ", " "),
            file,
        )
