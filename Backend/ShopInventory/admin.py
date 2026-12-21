from django.contrib import admin
from .models import Category, Inventory, Product, Supplier

admin.site.register(Category)
admin.site.register(Inventory)
admin.site.register(Product)
admin.site.register(Supplier)
