"""
Django admin back end
"""
# pylint: disable=R0903

from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.contrib import admin
from django import forms
from django.shortcuts import render, redirect
from django.urls import path
from django.views.decorators.http import require_POST

from .aggregates import recalculate_aggregates
from .models import AdministrativeDivision, ZipCode
from .import_helpers import import_gvz_data, import_zip_data, crawl_contact_address

class CsvImportForm(forms.Form):
    """
    Simple form to add CSV button
    """
    csv_file = forms.FileField()

class RecalculatingAdmin(admin.ModelAdmin):
    """
    Keep the stored sums of the hierarchy up to date after changes in the admin
    """
    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        recalculate_aggregates()

    def delete_model(self, request, obj):
        super().delete_model(request, obj)
        recalculate_aggregates()

    def delete_queryset(self, request, queryset):
        super().delete_queryset(request, queryset)
        recalculate_aggregates()

@admin.register(AdministrativeDivision)
class AdministrativeDivisionAdmin(RecalculatingAdmin):
    """
    Extend AdministrativeDivision with CSV import functionality
    """
    change_list_template = "admin/administrative_division_changelist.html"

    def get_urls(self):
        """
        Extend URLs list with import path
        """
        urls = super().get_urls()
        my_urls = [
            path('import-csv/', self.admin_site.admin_view(self.import_csv)),
            path('crawl-contact-addresses/',
                 self.admin_site.admin_view(require_POST(self.crawl_contact_addresses)))
        ]
        return my_urls + urls

    def import_csv(self, request):
        """
        Handle CSV form requests
        """
        if not (self.has_add_permission(request) and self.has_change_permission(request)):
            raise PermissionDenied
        if request.method == "POST":
            import_gvz_data(request.FILES["csv_file"].read().decode())
            self.message_user(request, "Your csv file has been imported")
            return redirect("..")
        form = CsvImportForm()
        payload = {"form": form}
        return render(
            request, "admin/csv_form.html", payload
        )

    def crawl_contact_addresses(self, request):
        """
        Contact statisticportal.de API and extract contact information.
        Changes data and is therefore only reachable via POST.
        """
        if not self.has_change_permission(request):
            raise PermissionDenied
        payload = {"updated": []}
        divisions = AdministrativeDivision.objects.filter(
            (Q(office_street=None) | Q(office_city=None) | Q(office_zip=None)
             | Q(office_name=None)) & Q(division_category=60))
        for division in divisions:
            result = crawl_contact_address(division.ags)
            division.office_street = result["office_street"]
            division.office_city = result["office_city"]
            division.office_name = result["office_name"]
            division.save()
            payload["updated"].append(division.ags)
        return render(
            request, "admin/crawled_list.html", payload
        )

@admin.register(ZipCode)
class ZipCodeAdmin(RecalculatingAdmin):
    """
    Extend ZipCodes admin with CSV import functionality
    """
    change_list_template = "admin/administrative_division_changelist.html"

    def get_urls(self):
        """
        Extend URLs with CSV import path
        """
        urls = super().get_urls()
        my_urls = [
            path('import-csv/', self.admin_site.admin_view(self.import_csv)),
        ]
        return my_urls + urls

    def import_csv(self, request):
        """
        Handle CSV import requests
        """
        if not (self.has_add_permission(request) and self.has_change_permission(request)):
            raise PermissionDenied
        if request.method == "POST":
            import_zip_data(request.FILES["csv_file"].read().decode())
            self.message_user(request, "Your csv file has been imported")
            return redirect("..")
        form = CsvImportForm()
        payload = {"form": form}
        return render(
            request, "admin/csv_form.html", payload
        )
