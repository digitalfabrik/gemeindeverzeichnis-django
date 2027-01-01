"""
Recalculate the stored sums of the division hierarchy
"""
from django.core.management.base import BaseCommand

from gvz.aggregates import recalculate_aggregates


class Command(BaseCommand):
    """
    Only needed after changing divisions or zip codes outside of the admin
    """
    help = "Recalculate accumulated population, area and zip codes of all divisions"

    def handle(self, *args, **options):
        self.stdout.write("Updated %d divisions" % recalculate_aggregates())
