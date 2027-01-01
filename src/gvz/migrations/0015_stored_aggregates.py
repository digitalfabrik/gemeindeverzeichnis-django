"""
Store the accumulated values of the hierarchy and fill them for existing data
"""
from django.db import migrations, models

from gvz.aggregates import recalculate_aggregates


def fill_aggregates(apps, schema_editor):  # pylint: disable=W0613
    """
    Calculate the new columns for the divisions that already exist
    """
    recalculate_aggregates(apps.get_model("gvz", "AdministrativeDivision"),
                           apps.get_model("gvz", "ZipCode"))


class Migration(migrations.Migration):

    dependencies = [
        ('gvz', '0014_alter_administrativedivision_division_type'),
    ]

    operations = [
        migrations.AddField(
            model_name='administrativedivision',
            name='citizens_total_accumulated',
            field=models.IntegerField(editable=False, null=True),
        ),
        migrations.AddField(
            model_name='administrativedivision',
            name='citizens_female_accumulated',
            field=models.IntegerField(editable=False, null=True),
        ),
        migrations.AddField(
            model_name='administrativedivision',
            name='citizens_male_accumulated',
            field=models.IntegerField(editable=False, null=True),
        ),
        migrations.AddField(
            model_name='administrativedivision',
            name='area_accumulated',
            field=models.FloatField(editable=False, null=True),
        ),
        migrations.AddField(
            model_name='administrativedivision',
            name='zip_codes',
            field=models.JSONField(default=list, editable=False),
        ),
        migrations.RunPython(fill_aggregates, migrations.RunPython.noop),
    ]
