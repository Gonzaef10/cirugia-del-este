from django.contrib import admin
from .models import Category, ProductType, Product


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    search_fields = ("name",)


@admin.register(ProductType)
class ProductTypeAdmin(admin.ModelAdmin):
    search_fields = ("name",)


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ("code", "name", "category", "product_type", "stock_min", "stock_current", "status")
    list_filter = ("category", "product_type", "active")
    search_fields = ("code", "name")
