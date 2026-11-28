import inspect

from django.contrib import admin
from django.db import models


def auto_register(module, exclude=()):
    for _, obj in inspect.getmembers(module, inspect.isclass):
        if not issubclass(obj, models.Model) or obj._meta.abstract:
            continue
        if obj.__module__ != module.__name__ or obj.__name__ in exclude:
            continue
        fields = [f.name for f in obj._meta.concrete_fields if not f.many_to_many][:6]
        admin_cls = type(
            f"{obj.__name__}Admin",
            (admin.ModelAdmin,),
            {"list_display": fields, "list_per_page": 50, "show_full_result_count": False},
        )
        try:
            admin.site.register(obj, admin_cls)
        except admin.sites.AlreadyRegistered:
            continue
