from django.contrib import admin
from .models import Product

@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    readonly_fields = ['code']
    list_display = ['code', 'name', 'price', 'occasion', 'available', 'featured', 'display_order']
    list_editable = ['price', 'available', 'featured', 'display_order']
    list_filter = ['occasion', 'available', 'featured']
    search_fields = ['code', 'name', 'description']

admin.site.site_header = 'Flower Hunt'
admin.site.site_title = 'Flower Hunt admin'
admin.site.index_title = 'Your flower shop'
