"""Clearance file transfer workflow — ported from Thosmamis TransferService."""

from django.db import transaction
from django.db.models import Q

from apps.accounts.models import Membership
from apps.clearance.models import ClearanceFile, FileTransfer
from apps.departments.models import Department, DepartmentAssignment
from apps.departments.models.assignment import (
    home_assignment_for,
    home_department_for,
    is_declaration_department,
    is_finance_department,
    is_operations_department,
)


def user_department(user):
    return home_department_for(user)


def dept_category(dept) -> str:
    return (getattr(dept, "category", "") or "").strip().lower() if dept else ""


def dept_name_lower(dept) -> str:
    return (getattr(dept, "name", "") or "").strip().lower() if dept else ""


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

    @classmethod
    def user_is_finance_hod(cls, user, tenant) -> bool:
        fin = cls.get_department_for_lane("finance")
        if fin and cls.user_is_head_of_department(user, fin, tenant):
            return True
        return bool(user and user.is_head_of_finance(tenant) and is_finance_department(user_department(user)))

    @classmethod
    def user_is_declaration_hod(cls, user, tenant) -> bool:
        decl = cls.get_department_for_lane("declaration")
        if decl and cls.user_is_head_of_department(user, decl, tenant):
            return True
        return bool(
            user
            and user.is_hod(tenant)
            and is_declaration_department(user_department(user))
        )

    @classmethod
    def user_may_start_declaration_flow(cls, user, tenant) -> bool:
        """Owner/admin or Declaration HOD may start a new file (pre-first-transfer)."""
        if not user or not user.is_authenticated:
            return False
        if getattr(user, "is_platform_admin", False):
            return True
        from apps.clearance.permissions import is_owner_or_admin
        return is_owner_or_admin(user, tenant) or cls.user_is_declaration_hod(user, tenant)

    @classmethod
    def user_is_operations_hod(cls, user, tenant) -> bool:
        ops = cls.get_department_for_lane("operations")
        if ops and cls.user_is_head_of_department(user, ops, tenant):
            return True
        return bool(user and user.is_hod(tenant) and is_operations_department(user_department(user)))

    @classmethod
    def user_is_any_head(cls, user, tenant) -> bool:
        if not user or not user.is_authenticated:
            return False
        if user.is_hod(tenant) or user.is_head_of_finance(tenant):
            return True
        return DepartmentAssignment.objects.filter(user=user, seat=DepartmentAssignment.SEAT_HEAD).exists()

    @classmethod
    def user_is_head_of_department(cls, user, department, tenant) -> bool:
        if not user or not department:
            return False
        if DepartmentAssignment.objects.filter(
            user=user, department=department, seat=DepartmentAssignment.SEAT_HEAD,
        ).exists():
            return True
        # Legacy single-home rows: global archetype still describes the home seat.
        if DepartmentAssignment.objects.filter(user=user, is_home=False).exists():
            return False
        home = home_assignment_for(user)
        if not home or home.department_id != department.id:
            return False
        if is_finance_department(department):
            return bool(user.is_head_of_finance(tenant) or user.is_hod(tenant))
        return bool(user.is_hod(tenant))

    @classmethod
    def file_lane_department(cls, file: ClearanceFile, user=None) -> Department | None:
        last = cls.get_last_transfer(file)
        if last and last.to_department_id:
            return last.to_department
        if user is not None:
            return user_department(user)
        return None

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
        user_ids = DepartmentAssignment.objects.filter(
            department=department, seat=DepartmentAssignment.SEAT_HEAD,
        ).values_list("user_id", flat=True)
        memberships = Membership.objects.filter(
            tenant=tenant, status="active", user_id__in=user_ids,
        ).select_related("user")
        return [m.user for m in memberships]

    @classmethod
    def get_staff_for_department(cls, department: Department, tenant) -> list:
        if not department:
            return []
        hod_ids = {u.id for u in cls.get_hods_for_department(department, tenant)}
        staff_ids = DepartmentAssignment.objects.filter(
            department=department,
        ).exclude(user_id__in=hod_ids).values_list("user_id", flat=True)
        memberships = Membership.objects.filter(
            tenant=tenant, status="active", user_id__in=staff_ids,
        ).select_related("user")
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
        if tenant and to_department and not cls.user_is_head_of_department(to_user, to_department, tenant):
            return "Assigned"
        if tenant and not to_department and not cls.user_is_any_head(to_user, tenant):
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
        if from_user and to_user and from_user.id == to_user.id:
            raise ValueError("You cannot transfer a file to yourself.")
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
                f"{transfer.file.file_ref} accepted",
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
        pairs: list[tuple] = []

        def add_users(people, dept=None):
            for person in people or []:
                pairs.append((person, dept))

        def pack(u, dept=None):
            d = dept or user_department(u)
            return {
                "user_id": str(u.id),
                "email": u.email,
                "display_name": u.display_name or u.email,
                "is_hod": bool(d and cls.user_is_head_of_department(u, d, tenant)),
                "department_id": str(d.id) if d else None,
                "department_name": d.name if d else None,
                "department_category": dept_category(d) if d else None,
            }

        rejection_return = cls.last_is_rejection_return(file)
        lane = last.to_department if last and last.to_department_id else None
        acts_as_lane_head = bool(lane and cls.user_is_head_of_department(user, lane, tenant))

        def add_declaration_hod_hold(decl_dept):
            add_users(cls.get_staff_for_department(decl_dept, tenant) if decl_dept else [], decl_dept)
            if not policy.get("skip_operations"):
                ops = cls.get_department_for_lane("operations")
                add_users(cls.get_hods_for_department(ops, tenant) if ops else [], ops)
            else:
                fin = cls.get_department_for_lane("finance")
                add_users(cls.get_hods_for_department(fin, tenant) if fin else [], fin)

        def add_operations_hod_hold(ops_dept):
            add_users(cls.get_staff_for_department(ops_dept, tenant) if ops_dept else [], ops_dept)
            fin = cls.get_department_for_lane("finance")
            add_users(cls.get_hods_for_department(fin, tenant) if fin else [], fin)

        if cls.user_may_start_declaration_flow(user, tenant) and last is None:
            decl = cls.get_department_for_lane("declaration") or user_department(user)
            add_users(cls.get_staff_for_department(decl, tenant) if decl else [], decl)

        elif acts_as_lane_head and is_declaration_department(lane) and last:
            add_declaration_hod_hold(cls.get_department_for_lane("declaration") or lane)

        elif acts_as_lane_head and is_operations_department(lane):
            if rejection_return or cls.ops_hod_ready_to_forward_to_finance(file, user, tenant):
                add_operations_hod_hold(cls.get_department_for_lane("operations") or lane)
            else:
                ops = cls.get_department_for_lane("operations") or lane
                add_users(cls.get_staff_for_department(ops, tenant) if ops else [], ops)

        elif acts_as_lane_head and is_finance_department(lane) and cls.file_history_touches_ops_or_finance(file):
            fin = cls.get_department_for_lane("finance") or lane
            ops = cls.get_department_for_lane("operations")
            add_users(cls.get_staff_for_department(fin, tenant) if fin else [], fin)
            if ops:
                add_users(cls.get_staff_for_department(ops, tenant), ops)

        elif cls.user_is_declaration_hod(user, tenant) and last:
            add_declaration_hod_hold(
                cls.get_department_for_lane("declaration") or user_department(user)
            )

        elif cls.user_is_operations_hod(user, tenant):
            if rejection_return or cls.ops_hod_ready_to_forward_to_finance(file, user, tenant):
                add_operations_hod_hold(
                    cls.get_department_for_lane("operations") or user_department(user)
                )
            else:
                ops = cls.get_department_for_lane("operations") or user_department(user)
                add_users(cls.get_staff_for_department(ops, tenant) if ops else [], ops)

        elif cls.user_is_finance_hod(user, tenant) and cls.file_history_touches_ops_or_finance(file):
            fin = cls.get_department_for_lane("finance") or user_department(user)
            ops = cls.get_department_for_lane("operations")
            add_users(cls.get_staff_for_department(fin, tenant) if fin else [], fin)
            if ops:
                add_users(cls.get_staff_for_department(ops, tenant), ops)

        elif cls.user_is_any_head(user, tenant) and cls.get_current_holder(file) == user:
            lane_dept = lane or user_department(user)
            add_users(cls.get_staff_for_department(lane_dept, tenant) if lane_dept else [], lane_dept)

        seen = set()
        out = []
        for u, dept in pairs:
            if user and u.id == user.id:
                continue
            if u.id in seen:
                continue
            seen.add(u.id)
            out.append(pack(u, dept))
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
        lane = last.to_department if last and last.to_department_id else user_department(user)
        is_lane_head = bool(lane and cls.user_is_head_of_department(user, lane, tenant))
        if not lane:
            is_lane_head = cls.user_is_any_head(user, tenant)

        can_transfer = bool(
            ((is_current_holder and is_lane_head) or can_initial_declaration_hod)
            and not can_accept_reject
        )
        if can_transfer and is_finance_hod and not downstream_open:
            can_transfer = False

        can_submit_to_hod = bool(is_current_holder and not can_accept_reject and not is_lane_head)
        can_update_status = bool((is_current_holder or can_initial_declaration_hod) and not can_accept_reject)
        if can_update_status and is_finance_hod and not downstream_open:
            can_update_status = False

        can_edit_file = bool(last is None and cls.user_may_edit_clearance_metadata(user, tenant))
        can_update_declaration_refs = cls.user_may_update_declaration_refs(file, user, tenant)
        can_upload_documents = cls.user_may_upload_clearance_documents(file, user, tenant)

        return {
            "can_accept_reject": can_accept_reject,
            "can_transfer": can_transfer,
            "can_submit_to_hod": can_submit_to_hod,
            "can_update_status": can_update_status,
            "can_edit_file": can_edit_file,
            "can_edit_financials": cls.user_may_edit_financials(user, tenant),
            "can_update_declaration_refs": can_update_declaration_refs,
            "can_upload_documents": can_upload_documents,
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
            "can_edit_financials": False,
            "can_update_declaration_refs": False,
            "can_upload_documents": False,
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
            if not user or h.id != user.id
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
        decl = cls.get_department_for_lane("declaration")
        if decl and cls.user_is_head_of_department(user, decl, tenant):
            return False
        if user.is_hod(tenant) and is_declaration_department(user_department(user)):
            return False
        if decl and DepartmentAssignment.objects.filter(user=user, department=decl).exists():
            return True
        dept = user_department(user)
        return is_declaration_department(dept)

    @classmethod
    def file_is_in_declaration_lane(cls, file: ClearanceFile) -> bool:
        last = cls.get_last_transfer(file)
        if last is None:
            return True
        return is_declaration_department(last.to_department)

    @classmethod
    def _pending_incoming_transfer(cls, file: ClearanceFile, user) -> bool:
        last = cls.get_last_transfer(file)
        return bool(
            user and last and last.transfer_type in ("Sent", "Submitted")
            and last.to_user_id == user.id
        )

    @classmethod
    def user_may_update_declaration_refs(cls, file: ClearanceFile, user, tenant) -> bool:
        """PAD/TANSAD: Declaration HOD/owner before the first transfer, or the
        current holder while the file is still in the Declaration lane."""
        if not user or not user.is_authenticated:
            return False
        if cls._pending_incoming_transfer(file, user):
            return False
        if not cls.file_is_in_declaration_lane(file):
            return False
        holder = cls.get_current_holder(file)
        if holder and holder.id == user.id:
            return True
        last = cls.get_last_transfer(file)
        return last is None and cls.user_may_start_declaration_flow(user, tenant)

    @classmethod
    def user_may_upload_clearance_documents(cls, file: ClearanceFile, user, tenant) -> bool:
        """Generic document upload on a clearance file — current holder, or
        Declaration HOD/owner before the first transfer."""
        if not user or not user.is_authenticated:
            return False
        if cls._pending_incoming_transfer(file, user):
            return False
        holder = cls.get_current_holder(file)
        if holder and holder.id == user.id:
            return True
        last = cls.get_last_transfer(file)
        return last is None and cls.user_may_start_declaration_flow(user, tenant)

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
    def user_may_create_clearance_file(cls, user, tenant) -> bool:
        """Who may open a clearance file. Today any active workspace member
        (a secretary or front desk can open files), the same as the create
        endpoint. Kept in one place so tightening it also tightens who may
        attach a new file's intake documents."""
        if not user or not user.is_authenticated:
            return False
        if getattr(user, "is_platform_admin", False):
            return True
        return bool(tenant and Membership.objects.filter(user=user, tenant=tenant, status="active").exists())

    @classmethod
    def user_may_attach_creation_documents(cls, file, user, tenant) -> bool:
        """Intake documents. Before the file is assigned -- no transfer yet and
        no assignee -- the file's creator, or anyone who may create clearance
        files (a secretary or front desk; Thosmamis: "the creator, before
        assignment"). After it: whoever may act on the file (holder / HOD /
        owner), checked by the caller through CanActOnClearanceFile."""
        # A direct assign() makes no transfer, so the assignee closes the window too.
        if file.assigned_to_id or cls.get_last_transfer(file) is not None:
            return False
        if file.created_by_id and user and file.created_by_id == getattr(user, "id", None):
            return True
        return cls.user_may_create_clearance_file(user, tenant)

    @classmethod
    def user_may_edit_financials(cls, user, tenant) -> bool:
        """Record the agreed quote, agency fee, debt note and rate at any stage.
        Thosmamis parity: Finance and the MD -- here Finance (HOD or staff) and
        the workspace owner/admin. Not tied to who holds the file."""
        if not user or not user.is_authenticated:
            return False
        if getattr(user, "is_platform_admin", False):
            return True
        from apps.clearance.permissions import is_owner_or_admin
        if is_owner_or_admin(user, tenant):
            return True
        if cls.user_is_finance_hod(user, tenant):
            return True
        return is_finance_department(user_department(user))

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
            f"{file.file_ref} {verb}",
            f"{sender} {verb.replace('to you', '').strip()} {file.file_ref}.".replace("  ", " "),
            file,
        )
