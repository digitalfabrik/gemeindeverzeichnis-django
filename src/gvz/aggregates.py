"""
Stored sums over the division hierarchy (population, area, zip codes)
"""
from collections import defaultdict
from functools import wraps

MUNICIPALITY = 60
FIELDS = ["citizens_total_accumulated", "citizens_female_accumulated",
          "citizens_male_accumulated", "area_accumulated", "zip_codes"]


def recalculate_aggregates(division_model=None, zip_model=None):
    """
    Recalculate the stored sums of all divisions and return the number of
    changed divisions. Needs two queries to read, whatever the size of the
    hierarchy, and only writes divisions with changed values.

    Has to run after every change of divisions or zip codes. The models can
    be passed in to use this in a migration.
    """
    if division_model is None:
        from .models import AdministrativeDivision, ZipCode  # pylint: disable=C0415
        division_model, zip_model = AdministrativeDivision, ZipCode

    divisions = {division.pk: division for division in division_model.objects.order_by("pk")}
    children = defaultdict(list)
    for division in divisions.values():
        if division.parent_id in divisions:
            children[division.parent_id].append(division.pk)
    own_zip_codes = defaultdict(list)
    for division_id, zip_code in zip_model.objects.order_by("pk").values_list(
            "administrative_division_id", "zip_code"):
        own_zip_codes[division_id].append(zip_code)

    # Parents before their children. Starting again from every division not
    # yet seen makes sure that a loop in broken data cannot hide divisions.
    order = []
    seen = set()
    roots = [pk for pk, division in divisions.items() if division.parent_id not in divisions]
    for start in roots + list(divisions):
        stack = [start]
        while stack:
            key = stack.pop()
            if key not in seen:
                seen.add(key)
                order.append(key)
                stack.extend(children[key])

    results = {}
    changed = []
    for key in reversed(order):
        division = divisions[key]
        below = [results[child] for child in children[key] if child in results]
        if division.division_category == MUNICIPALITY:
            sums = [division.citizens_total, division.citizens_female,
                    division.citizens_male, division.area]
        else:
            # missing values of a child count as 0
            sums = [sum(child[index] or 0 for child in below) for index in range(4)]
        zip_codes = [code for child in below for code in child[4]] + own_zip_codes[key]
        results[key] = sums + [zip_codes]
        if [getattr(division, field) for field in FIELDS] != results[key]:
            for field, value in zip(FIELDS, results[key]):
                setattr(division, field, value)
            changed.append(division)

    division_model.objects.bulk_update(changed, FIELDS, batch_size=200)
    return len(changed)


def recalculates_aggregates(function):
    """
    Decorator for functions that change divisions or zip codes. The sums are
    also recalculated if the function fails, as it may have saved some rows.
    """
    @wraps(function)
    def wrapper(*args, **kwargs):
        try:
            return function(*args, **kwargs)
        finally:
            recalculate_aggregates()
    return wrapper
