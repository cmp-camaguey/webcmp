from django.contrib import admin

from apps.legal.models import Contract


@admin.register(Contract)
class ContractAdmin(admin.ModelAdmin):
    list_display = ('number', 'customer', 'start_date', 'validity_years', 'record_active')
    list_filter = ('record_active',)
    search_fields = ('number', 'customer__company_name', 'customer__user__username')
