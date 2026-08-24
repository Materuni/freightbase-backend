import random
from datetime import date, timedelta
from decimal import Decimal

from django.core.management.base import BaseCommand, CommandError
from django_tenants.utils import schema_context


class Command(BaseCommand):
    help = "Populate a tenant schema with realistic demo data across every module, for analytics."

    def add_arguments(self, parser):
        parser.add_argument("--schema", required=True)
        parser.add_argument("--reset", action="store_true", help="Wipe existing demo rows first")

    def handle(self, *args, **o):
        from apps.tenants.models import Tenant
        tenant = Tenant.objects.filter(schema_name=o["schema"]).first()
        if not tenant:
            raise CommandError(f"No tenant with schema '{o['schema']}'.")
        random.seed(42)
        with schema_context(o["schema"]):
            self._seed(tenant, o["reset"])
        self.stdout.write(self.style.SUCCESS(f"Seeded demo data into '{o['schema']}'."))

    def _seed(self, tenant, reset):
        from apps.accounts.models import Membership
        from apps.directory.models import Client
        from apps.fleet.models import Vehicle, Driver
        from apps.transportation.models import Trip
        from apps.clearance.models import (
            ClearanceFile, ClearanceWorkflowType, ClearanceStage, ClearanceStatusEvent,
            ClearanceFileType, ClearanceSubFileType,
        )
        from apps.finance.models import Invoice, Payment
        from apps.fuel.models import FuelProvider, FuelStation, FuelOrder
        from apps.bond.models import BondAccount, InBondFile, ChassisUnit, ExBondFile, BondExtension
        from apps.branches.models import Branch, BranchAuthorization
        from apps.cash.models import RequestCategory, ServiceProvider, ShippingLine, CashRequest, ContainerDeposit
        from apps.letters.models import Organization, Address, LetterCategory, Letter
        from apps.notifications.services import notify

        owner_membership = Membership.objects.filter(tenant=tenant, role="owner", status="active").select_related("user").first()
        if not owner_membership:
            raise CommandError(f"Tenant '{tenant.schema_name}' has no active owner membership to attribute demo records to.")
        owner = owner_membership.user

        if reset:
            for M in (
                ChassisUnit, ExBondFile, BondExtension, InBondFile, BondAccount,
                ContainerDeposit, CashRequest, ShippingLine, ServiceProvider, RequestCategory,
                BranchAuthorization, Branch,
                Letter, Address, LetterCategory, Organization,
                ClearanceStatusEvent, Payment, Invoice, FuelOrder, FuelStation, FuelProvider,
                Trip, ClearanceFile, ClearanceSubFileType, ClearanceFileType,
                ClearanceStage, ClearanceWorkflowType, Driver, Vehicle, Client,
            ):
                M.all_objects.all().delete() if hasattr(M, "all_objects") else M.objects.all().delete()

        today = date.today()
        def dt(days_ago): return today - timedelta(days=days_ago)
        cities = ["Dar es Salaam", "Arusha", "Mwanza", "Dodoma", "Mbeya", "Tanga"]

        clients = [Client.objects.create(
            name=n, service_type=random.choice(["clearance", "transport", "both"]),
            city=random.choice(cities), country="Tanzania",
            phone=f"+2557{random.randint(10,99)}{random.randint(100000,999999)}",
            email=f"ops@{n.lower().replace(' ', '')}.co.tz",
        ) for n in ["Kilimanjaro Traders", "Serengeti Imports", "Zanzibar Spice Co", "Ruaha Minerals",
                    "Victoria Agro", "Selous Timber", "Ngorongoro Retail", "Pemba Foods",
                    "Tanga Cement", "Mikumi Motors", "Saadani Logistics Client", "Udzungwa Textiles"]]

        vtypes = ["truck", "trailer", "fuso", "pickup"]
        vstatus = ["available", "on_trip", "available", "assigned", "maintenance"]
        vehicles = [Vehicle.objects.create(
            name=f"{random.choice(['Scania','Isuzu','FAW','Hino','MAN'])} {i+1:02d}",
            plate_number=f"T{random.randint(100,999)}{random.choice('ABCDEFG')}{random.choice('HJKLMN')}{random.choice('PQR')}",
            vehicle_type=random.choice(vtypes), operational_status=random.choice(vstatus),
            capacity_tons=Decimal(random.choice([10, 20, 28, 30, 40])),
            manufacturer="—", year=random.randint(2015, 2024),
        ) for i in range(9)]
        drivers = [Driver.objects.create(full_name=n, license_number=f"DL{random.randint(10000,99999)}",
                   phone=f"+2556{random.randint(10,99)}{random.randint(100000,999999)}")
                   for n in ["Juma Ali", "Neema Said", "Baraka John", "Fatuma Musa", "Emmanuel Paul", "Grace Kimaro"]]

        from apps.clearance.services.catalog_seed import seed_clearance_file_type_catalog, seed_clearance_status_catalog
        seed_clearance_file_type_catalog()
        seed_clearance_status_catalog()
        cf_types = list(ClearanceFileType.objects.filter(
            name__in=["Sea Import", "Air Import", "Exbond", "Transit", "Bond"],
        ))
        cf_status = [
            "Opened", "Assigned", "Submitted", "Pending", "Pending_under_finance", "Closed",
        ]
        clearance_files = []
        for i in range(28):
            clearance_files.append(ClearanceFile.objects.create(
                client=random.choice(clients),
                file_type=random.choice(cf_types), bl_number=f"BL{random.randint(100000,999999)}",
                origin=random.choice(["Dar Port", "Mombasa", "Durban"]), destination=random.choice(cities),
                priority=random.choice(["standard", "standard", "high", "urgent"]),
                file_status=random.choice(cf_status), opened_date=dt(random.randint(0, 175)),
            ))

        tr_status = ["planned", "in_transit", "delivered", "returning", "completed", "completed", "cancelled"]
        trips = []
        for i in range(46):
            dep = dt(random.randint(0, 175))
            trips.append(Trip.objects.create(
                reference=f"TRP-{2026}{i+1:03d}", client=random.choice(clients),
                vehicle=random.choice(vehicles), driver=random.choice(drivers),
                origin=random.choice(["Dar Port", "Dar es Salaam", "Arusha"]),
                destination=random.choice(["Lusaka", "Lubumbashi", "Kigali", "Mwanza", "Mbeya"]),
                direction=random.choice(["go", "return"]),
                departure_date=dep, expected_return_date=dep + timedelta(days=random.randint(3, 14)),
                trip_status=random.choice(tr_status),
                quotation_amount=Decimal(random.randint(15, 90)) * 100000, currency="TZS",
            ))

        inv_status = ["draft", "sent", "partially_paid", "paid", "paid", "overdue"]
        for i in range(40):
            total = Decimal(random.randint(8, 120)) * 100000
            st = random.choice(inv_status)
            paid = total if st == "paid" else (total * Decimal("0.5") if st == "partially_paid" else Decimal(0))
            idt = dt(random.randint(0, 175))
            inv = Invoice.objects.create(
                invoice_number=f"INV-{2026}{i+1:03d}", client=random.choice(clients),
                invoice_type=random.choice(["clearance", "transport", "other"]),
                invoice_status=st, invoice_date=idt, due_date=idt + timedelta(days=30),
                subtotal=total, tax_amount=total * Decimal("0.18"), total_amount=total, paid_amount=paid,
            )
            if paid > 0:
                Payment.objects.create(invoice=inv, amount=paid, payment_date=idt + timedelta(days=random.randint(1, 25)),
                                       method=random.choice(["bank", "mobile", "cash"]))

        providers = [FuelProvider.objects.create(name=n, contact_phone="+255700000000")
                     for n in ["Oryx", "Puma Energy", "Total", "Lake Oil"]]
        stations = [FuelStation.objects.create(name=f"{p.name} {c}", provider=p, location=c)
                    for p in providers for c in random.sample(cities, 2)]
        fo_status = ["requested", "approved", "issued", "issued", "rejected"]
        for i in range(52):
            liters = Decimal(random.randint(80, 400))
            price = Decimal(random.choice([2900, 3000, 3100, 3200]))
            st = random.choice(fo_status)
            issued = liters if st == "issued" else Decimal(0)
            FuelOrder.objects.create(
                order_number=f"FO-{2026}{i+1:03d}", vehicle=random.choice(vehicles),
                trip=random.choice(trips), provider=random.choice(providers), station=random.choice(stations),
                liters_requested=liters, liters_issued=issued, unit_price=price,
                total_cost=issued * price, order_status=st, requested_by=owner,
            )

        # ── Clearance workflow: give a few files a real stage history ──────
        wt_import = ClearanceWorkflowType.objects.create(
            name="Import — Full Container", description="Standard import clearance for containerized cargo")
        for i, (nm, sla) in enumerate([("Documentation", 24), ("Customs Declaration", 48), ("Duty Assessment", 24), ("Release", 12)]):
            ClearanceStage.objects.create(workflow_type=wt_import, name=nm, order=i, sla_hours=sla)

        wt_export = ClearanceWorkflowType.objects.create(
            name="Export — Documentation Only", description="Export clearance without physical inspection")
        for i, (nm, sla) in enumerate([("Documentation", 12), ("Customs Declaration", 24), ("Release", 6)]):
            ClearanceStage.objects.create(workflow_type=wt_export, name=nm, order=i, sla_hours=sla)

        notes_pool = ["Documents verified", "Awaiting client paperwork", "Duty assessed and paid",
                      "Cleared for release", "Escalated to supervisor", "Query raised with customs"]
        for f in [x for x in clearance_files if x.file_status in ("Assigned", "Submitted", "Pending", "Pending_under_finance")][:14]:
            wt = wt_import if f.file_type.name == "Import" else wt_export
            f.start_workflow(wt, owner)
            for _ in range(random.randint(0, wt.stages.count() - 1)):
                if f.current_stage is None:
                    break
                f.advance_stage(owner, notes=random.choice(notes_pool))

        from apps.clearance.models import ClearanceStatusCatalog, ClearanceOperationalStatusEvent
        catalog = list(ClearanceStatusCatalog.internal.all())
        for f in clearance_files[:18]:
            if not catalog:
                break
            ClearanceOperationalStatusEvent.objects.create(
                file=f,
                status=random.choice(catalog),
                changed_by=owner,
            )

        # ── Bond ─────────────────────────────────────────────────────────
        bond_accounts = [BondAccount.objects.create(
            account_number=f"CB3-{1000+i}", bond_type=random.choice(["CB3", "CB4", "CB6", "CB8"]),
            taxpayer_tin=f"10{random.randint(100000,999999)}", valid_from=dt(300), valid_to=dt(-65),
            guarantee_amount=Decimal(random.choice([5, 10, 20])) * 1000000,
            current_balance=Decimal(random.randint(1, 15)) * 1000000,
        ) for i in range(3)]

        for i in range(10):
            units = random.randint(1, 5)
            ibf = InBondFile.objects.create(
                client=random.choice(clients), bond_account=random.choice(bond_accounts),
                bl_number=f"BL{random.randint(100000,999999)}", tansad_number=f"TSD{random.randint(10000,99999)}",
                number_of_units=units, bond_transportation_date=dt(random.randint(10, 150)),
                location=random.choice(["mikwambe", "kurasini", "both"]),
                close_status=random.choice(["pending", "pending", "closed"]),
            )
            for _ in range(units):
                cu = ChassisUnit.objects.create(inbond_file=ibf, chassis_number=f"CH{random.randint(100000,999999)}")
                if random.random() < 0.6:
                    cu.mark_released()
                    if random.random() < 0.5:
                        cu.mark_exited()
            if random.random() < 0.3:
                BondExtension.objects.create(
                    inbond_file=ibf, extension_number=1, period_start=dt(20), period_end=dt(-10),
                    extension_status=random.choice(["pending", "approved", "rejected"]))
            if ibf.close_status == "closed":
                ExBondFile.objects.create(
                    inbond_file=ibf, pad_number=f"PAD{random.randint(1000,9999)}",
                    number_of_units=ibf.number_of_units, released_date=dt(random.randint(1, 30)))

        # ── Branches ─────────────────────────────────────────────────────
        head_office = Branch.objects.create(
            name="Head Office", branch_code="HQ", is_head_office=True, manager=owner,
            balance_tzs=Decimal("20000000"), balance_usd=Decimal("5000"),
        )
        BranchAuthorization.objects.create(branch=head_office, user=owner)

        # ── Cash ─────────────────────────────────────────────────────────
        cash_categories = [RequestCategory.objects.create(name=n) for n in
                           ["Fuel", "Tolls", "Repairs", "Office Supplies", "Port Charges"]]
        cash_providers = [ServiceProvider.objects.create(name=n) for n in
                          ["Total Filling Station", "Jubilee Motors Workshop", "City Stationers"]]
        shipping_lines = [ShippingLine.objects.create(name=n) for n in ["MSC", "Maersk", "CMA CGM", "Evergreen"]]

        for i in range(25):
            amt = Decimal(random.randint(2, 50)) * 10000
            st = random.choice(["pending", "approved", "approved", "rejected"])
            pm = random.choice(["cash", "bank", "mobile"])
            cr = CashRequest.objects.create(
                description=random.choice(["Fuel for trip", "Vehicle repair", "Port handling fee", "Toll charges", "Office supplies"]),
                category=random.choice(cash_categories), service_provider=random.choice(cash_providers),
                currency="TZS", amount_requested=amt, urgency=random.choice(["normal", "normal", "urgent"]),
                preferred_payment_method=pm, requested_by=owner,
            )
            if st == "approved":
                cr.approve(owner, amount=amt)
                if random.random() < 0.7 and head_office.has_sufficient_balance("TZS", amt):
                    cr.process_payment(
                        processed_by=owner, branch=head_office, payment_method=pm,
                        amount=amt if random.random() < 0.6 else amt / 2,
                    )
            elif st == "rejected":
                cr.reject(owner, notes="Not within budget")

        for i in range(8):
            ContainerDeposit.objects.create(
                shipping_line=random.choice(shipping_lines), container_size=random.choice([20, 40]),
                amount=Decimal(random.randint(3, 8)) * 100000,
                deposit_status=random.choice(["pending", "paid", "cleared", "refunded"]),
            )

        # ── Letters ──────────────────────────────────────────────────────
        orgs = [Organization.objects.create(name=n, prefix=p, country="TZ", email=f"info@{p.lower()}.go.tz") for n, p in
                [("Tanzania Revenue Authority", "TRA"), ("Tanzania Ports Authority", "TPA"),
                 ("Tanzania Shipping Agencies Corporation", "TASAC")]]
        for o in orgs:
            Address.objects.create(organization=o, department="Customs", city="Dar es Salaam", is_default=True)

        letter_cats = [LetterCategory.objects.create(name=n) for n in
                      ["Extension Request", "Customs Query", "General Correspondence", "Duty Waiver Request"]]

        for i in range(15):
            st = random.choice(["pending", "approved", "approved", "sent", "sent", "rejected"])
            letter = Letter.objects.create(
                subject=random.choice(["Bond extension request", "Query on duty assessment",
                                       "Request for waiver", "General correspondence"]),
                content="Dear Sir/Madam,\n\nWe write to formally request your assistance with the above matter.\n\nRegards,\nMuniko Company Limited",
                sent_to=random.choice(orgs), category=random.choice(letter_cats),
                language=random.choice(["english", "english", "swahili"]),
                letter_date=dt(random.randint(0, 120)), created_by=owner,
            )
            if st == "rejected":
                letter.reject(owner, reason="Needs more supporting documents")
            elif st in ("approved", "sent"):
                letter.approve(owner)
                letter.sign(owner)
                if st == "sent":
                    letter.mark_sent()

        # ── Notifications ────────────────────────────────────────────────
        notify(owner, "Welcome to Freightbase", "Your workspace is set up and ready to go.", level="success", link="/dashboard")
        notify(owner, "Clearance files nearing SLA", "A few files are approaching their stage due date.", level="warning", link="/clearance")
        notify(owner, "Monthly report ready", "Your invoices report is ready to download.", level="info", link="/reports")
