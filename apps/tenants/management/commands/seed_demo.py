import random
from datetime import date, timedelta
from decimal import Decimal

from django.core.management.base import BaseCommand, CommandError
from django_tenants.utils import schema_context


class Command(BaseCommand):
    help = "Populate a tenant schema with realistic demo data for analytics."

    def add_arguments(self, parser):
        parser.add_argument("--schema", required=True)
        parser.add_argument("--reset", action="store_true", help="Wipe existing demo rows first")

    def handle(self, *args, **o):
        from apps.tenants.models import Tenant
        if not Tenant.objects.filter(schema_name=o["schema"]).exists():
            raise CommandError(f"No tenant with schema '{o['schema']}'.")
        random.seed(42)
        with schema_context(o["schema"]):
            self._seed(o["reset"])
        self.stdout.write(self.style.SUCCESS(f"Seeded demo data into '{o['schema']}'."))

    def _seed(self, reset):
        from apps.directory.models import Client
        from apps.fleet.models import Vehicle, Driver
        from apps.operations.models import ClearanceFile, Trip
        from apps.finance.models import Invoice, Payment
        from apps.fuel.models import FuelProvider, FuelStation, FuelOrder

        if reset:
            for M in (Payment, Invoice, FuelOrder, FuelStation, FuelProvider, Trip, ClearanceFile, Driver, Vehicle, Client):
                M.all_objects.all().delete()

        today = date.today()
        def dt(days_ago): return today - timedelta(days=days_ago)
        cities = ["Dar es Salaam", "Arusha", "Mwanza", "Dodoma", "Mbeya", "Tanga"]
        countries = ["Tanzania", "Zambia", "DRC", "Rwanda", "Burundi"]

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

        cf_types = ["import", "export", "exbond", "transit", "bond"]
        cf_status = ["opened", "assigned", "submitted", "pending", "under_finance", "closed"]
        for i in range(28):
            ClearanceFile.objects.create(
                file_number=f"CF-{2026}{i+1:03d}", client=random.choice(clients),
                file_type=random.choice(cf_types), bl_number=f"BL{random.randint(100000,999999)}",
                origin=random.choice(["Dar Port", "Mombasa", "Durban"]), destination=random.choice(cities),
                priority=random.choice(["standard", "standard", "high", "urgent"]),
                file_status=random.choice(cf_status), opened_date=dt(random.randint(0, 175)),
            )

        tr_status = ["planned", "assigned", "in_transit", "delivered", "completed", "completed", "cancelled"]
        trips = []
        for i in range(46):
            dep = dt(random.randint(0, 175))
            trips.append(Trip.objects.create(
                reference=f"TRP-{2026}{i+1:03d}", client=random.choice(clients),
                vehicle=random.choice(vehicles), driver=random.choice(drivers),
                origin=random.choice(["Dar Port", "Dar es Salaam", "Arusha"]),
                destination=random.choice(["Lusaka", "Lubumbashi", "Kigali", "Mwanza", "Mbeya"]),
                direction=random.choice(["import", "export", "domestic"]),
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
                total_cost=issued * price, order_status=st,
            )
