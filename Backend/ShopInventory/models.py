from django.db import models, transaction
from django.core.validators import MinValueValidator
from decimal import Decimal

from django.db.models import F
from django.core.exceptions import ValidationError


class Category(models.Model):
    name = models.CharField(max_length=100, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name


class Product(models.Model):
    category = models.ForeignKey(
        Category,
        on_delete=models.PROTECT,
        related_name="products"
    )

    name = models.CharField(max_length=200)


    description = models.TextField(blank=True)

    purchase_price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.00"))]
    )

    selling_price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.00"))]
    )

    minimum_stock = models.PositiveIntegerField(
        default=5
    )

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    updated_at = models.DateTimeField(
        auto_now=True
    )

    def __str__(self):
        return self.name


class Supplier(models.Model):
    name = models.CharField(max_length=200)

    phone = models.CharField(
        max_length=30,
        blank=True
    )

    email = models.EmailField(
        blank=True
    )

    address = models.TextField(
        blank=True
    )

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    def __str__(self):
        return self.name


class Inventory(models.Model):
    product = models.OneToOneField(
        Product,
        on_delete=models.CASCADE,
        related_name="inventory"
    )

    quantity = models.PositiveIntegerField(
        default=0
    )

    updated_at = models.DateTimeField(
        auto_now=True
    )

    def __str__(self):
        return f"{self.product.name} - {self.quantity}"

    @transaction.atomic
    def increase_stock(self, amount):

        if amount <= 0:
            raise ValidationError(
                "Amount must be greater than zero."
            )

        Inventory.objects.filter(pk=self.pk).update(
            quantity=F("quantity") + amount
        )

        self.refresh_from_db()

    @transaction.atomic
    def decrease_stock(self, amount):

        if amount <= 0:
            raise ValidationError(
                "Amount must be greater than zero."
            )

        updated = Inventory.objects.filter(
            pk=self.pk,
            quantity__gte=amount
        ).update(
            quantity=F("quantity") - amount
        )

        if not updated:
            raise ValidationError(
                "Insufficient stock to decrease."
            )

        self.refresh_from_db()
