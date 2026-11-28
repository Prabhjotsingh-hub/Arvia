from django.core.management.base import BaseCommand

from apps.accounts.models import Organization, User
from apps.marketdata.models import Company, Watchlist

UNIVERSE = [
    ("TCS.NS", "Tata Consultancy Services Ltd.", "Information Technology"),
    ("HDFCBANK.NS", "HDFC Bank Ltd.", "Banking & Financial Services"),
    ("RELIANCE.NS", "Reliance Industries Ltd.", "Energy"),
    ("HINDUNILVR.NS", "Hindustan Unilever Ltd.", "FMCG"),
    ("SUNPHARMA.NS", "Sun Pharmaceutical Industries Ltd.", "Pharmaceuticals"),
    ("TATAMOTORS.NS", "Tata Motors Ltd.", "Automobile"),
    ("BHARTIARTL.NS", "Bharti Airtel Ltd.", "Telecom"),
]


class Command(BaseCommand):
    help = "Seed the pilot company universe and an optional demo organisation."

    def add_arguments(self, parser):
        parser.add_argument("--demo-org", action="store_true")
        parser.add_argument("--email", default="analyst@arvia.local")
        parser.add_argument("--password", default="ChangeMe-12345")

    def handle(self, *args, **options):
        companies = []
        for symbol, name, sector in UNIVERSE:
            company, _ = Company.objects.update_or_create(
                symbol=symbol,
                exchange=Company.Exchange.NSE,
                defaults={"name": name, "sector": sector, "currency": "INR", "is_pilot": True, "is_active": True},
            )
            companies.append(company)
        self.stdout.write(self.style.SUCCESS(f"Seeded {len(companies)} companies"))
        if options["demo_org"]:
            organization, _ = Organization.objects.get_or_create(slug="demo-research-desk", defaults={"name": "Demo Research Desk"})
            user, created = User.objects.get_or_create(
                email=options["email"],
                defaults={"full_name": "Demo Admin", "organization": organization, "role": User.Role.ADMIN},
            )
            if created:
                user.set_password(options["password"])
                user.save()
            for company in companies:
                Watchlist.objects.get_or_create(organization=organization, company=company)
            self.stdout.write(self.style.SUCCESS(f"Demo org ready: {user.email}"))
