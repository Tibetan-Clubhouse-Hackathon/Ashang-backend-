from django.core.management.base import BaseCommand
from django.utils import timezone

from profiles.models import CandidateToken


class Command(BaseCommand):
    help = "Delete expired discovery candidate tokens."

    def handle(self, *args, **options):
        deleted, _ = CandidateToken.objects.filter(expires_at__lte=timezone.now()).delete()
        self.stdout.write(f"Deleted {deleted} expired candidate token records.")
