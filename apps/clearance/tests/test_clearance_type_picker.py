"""One picker sets the clearance type and subtype: a subtype brings its own
type, a subtype of another type is refused, and changing the type drops a
subtype that no longer belongs to it."""
import uuid
from datetime import date

import pytest
from django_tenants.utils import schema_context

from apps.clearance.models import ClearanceFileType, ClearanceSubFileType
from apps.clearance.serializers.clearance_file import ClearanceFileSerializer
from apps.clearance.tests.test_clearance_ops_parity import make_file, make_tenant
from apps.directory.models import Client

pytestmark = pytest.mark.django_db


def test_subtype_sets_its_type_and_mismatch_is_refused():
    tenant = make_tenant(f"t_cf_types_{uuid.uuid4().hex[:8]}")
    with schema_context(tenant.schema_name):
        client = Client.objects.create(name="Acme")
        air = ClearanceFileType.objects.create(name="Air Import")
        sea = ClearanceFileType.objects.create(name="Sea Import")
        personal = ClearanceSubFileType.objects.create(clearance_file_type=air, name="Personal effects")

        s = ClearanceFileSerializer(data={"client": str(client.id), "description": "Boxes",
                                          "clearance_sub_type": str(personal.id), "eta": "2026-12-01"})
        assert s.is_valid(), s.errors
        f = s.save()
        assert f.file_type_id == air.id and f.clearance_sub_type_id == personal.id
        assert f.opened_date == date(2026, 12, 1)  # eta is the opened_date the ETA filter reads

        bad = ClearanceFileSerializer(data={"client": str(client.id), "description": "Boxes",
                                            "file_type": str(sea.id), "clearance_sub_type": str(personal.id)})
        assert not bad.is_valid() and "clearance_sub_type" in bad.errors

        moved = ClearanceFileSerializer(f, data={"file_type": str(sea.id), "vessel_arrived_on": "2026-12-03"}, partial=True)
        assert moved.is_valid(), moved.errors
        f = moved.save()
        assert f.file_type_id == sea.id and f.clearance_sub_type_id is None
        assert f.vessel_arrived_on == date(2026, 12, 3)
