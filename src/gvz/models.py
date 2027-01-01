"""
Model for municipalities and zip codes
"""
# pylint: disable=R0903

from django.core.exceptions import ValidationError
from django.db import models

from .constants import DIVISION_CATEGORIES, ADMINISTRATIVE_TYPES


class AdministrativeDivision(models.Model):
    """
    GVZ line (administrative division)
    """
    ags = models.CharField(unique=True, max_length=9)
    name = models.CharField(max_length=255, blank=True)
    parent = models.ForeignKey('self', blank=True, null=True,
                               on_delete=models.CASCADE, related_name="children")
    division_category = models.IntegerField(choices=DIVISION_CATEGORIES)
    division_type = models.IntegerField(choices=ADMINISTRATIVE_TYPES)
    office_name = models.CharField(max_length=128, blank=True, null=True)
    office_zip = models.CharField(max_length=5, blank=True, null=True)
    office_street = models.CharField(max_length=255, blank=True, null=True)
    office_city = models.CharField(max_length=255, blank=True, null=True)
    area = models.FloatField(blank=True, null=True)
    citizens_total = models.IntegerField(blank=True, null=True)
    citizens_female = models.IntegerField(blank=True, null=True)
    citizens_male = models.IntegerField(blank=True, null=True)
    population_density = models.FloatField(blank=True, null=True)
    longitude = models.FloatField(blank=True, null=True)
    latitude = models.FloatField(blank=True, null=True)
    travel_code = models.CharField(max_length=4, blank=True, null=True)
    travel_name = models.CharField(max_length=128, blank=True, null=True)
    # Sums over the whole subtree. They are stored, because calculating them
    # for each API response takes queries for every descendant. They are
    # written by gvz.aggregates.recalculate_aggregates() only.
    citizens_total_accumulated = models.IntegerField(null=True, editable=False)
    citizens_female_accumulated = models.IntegerField(null=True, editable=False)
    citizens_male_accumulated = models.IntegerField(null=True, editable=False)
    area_accumulated = models.FloatField(null=True, editable=False)
    zip_codes = models.JSONField(default=list, editable=False)

    class Meta:
        """
        Django model meta information
        """
        indexes = [
            models.Index(fields=['ags',]),
            models.Index(fields=['division_type',]),
            models.Index(fields=['division_category',]),
            models.Index(fields=['name',]),
        ]

    def __str__(self):
        category = self.get_division_category_display()
        if category is None:
            category = ""
        return (self.name + " (AGS: " + self.ags + ", Kategorie: " +
                category + ") ")

    def would_create_cycle(self, parent):
        """
        Check if using the given division as parent would make this
        division its own ancestor.
        """
        seen = set()
        while parent is not None and parent.pk not in seen:
            if parent.pk == self.pk:
                return True
            seen.add(parent.pk)
            parent = parent.parent
        # a loop among the ancestors themselves is broken data as well
        return parent is not None

    def clean(self):
        """
        Reject parents that would create a loop in the hierarchy
        """
        super().clean()
        if self.parent is not None and self.would_create_cycle(self.parent):
            raise ValidationError(
                {"parent": "A division cannot be its own ancestor."})

    @property
    def division_category_name(self):
        """
        Return display name of division category
        """
        return self.get_division_category_display()

    @property
    def division_type_name(self):
        """
        Return display name of division type
        """
        return self.get_division_type_display()

    @property
    def citizens_accumulated(self):
        """
        Population of this division and everything below it
        """
        return {"total": self.citizens_total_accumulated,
                "female": self.citizens_female_accumulated,
                "male": self.citizens_male_accumulated}

class ZipCode(models.Model):
    """
    zip codes for administrative divisions
    """
    zip_code = models.CharField(max_length=5)
    administrative_division = models.ForeignKey(AdministrativeDivision,
                                                on_delete=models.CASCADE,
                                                related_name="zip_codes_objects")

    class Meta:
        """
        Django model meta information
        """
        unique_together = ('zip_code', 'administrative_division',)
        indexes = [
            models.Index(fields=['zip_code',]),
        ]

    def __str__(self):
        return str(self.zip_code) + ": " + str(self.administrative_division)
