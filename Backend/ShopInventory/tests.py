from django.test import TestCase
from django.test import override_settings
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework.test import APITestCase
from unittest.mock import patch

from .models import Category, Inventory, Product, Supplier
from .views import _fetch_db_context


class InventoryModelTests(TestCase):
    def setUp(self):
        category = Category.objects.create(name="Food")
        product = Product.objects.create(
            category=category,
            name="Rice",
            purchase_price="10.00",
            selling_price="12.00",
        )
        self.inventory = Inventory.objects.create(product=product, quantity=5)

    def test_increase_stock(self):
        self.inventory.increase_stock(3)

        self.assertEqual(self.inventory.quantity, 8)

    def test_decrease_stock(self):
        self.inventory.decrease_stock(2)

        self.assertEqual(self.inventory.quantity, 3)

    def test_rejects_non_positive_stock_changes(self):
        with self.assertRaises(DjangoValidationError):
            self.inventory.increase_stock(0)

        with self.assertRaises(DjangoValidationError):
            self.inventory.decrease_stock(0)

    def test_rejects_decrease_beyond_available_stock(self):
        with self.assertRaises(DjangoValidationError):
            self.inventory.decrease_stock(6)

        self.inventory.refresh_from_db()
        self.assertEqual(self.inventory.quantity, 5)


class InventoryApiTests(APITestCase):
    def setUp(self):
        self.category = Category.objects.create(name="Food")
        product = Product.objects.create(
            category=self.category,
            name="Rice",
            purchase_price="10.00",
            selling_price="12.00",
        )
        self.inventory = Inventory.objects.create(product=product, quantity=5)

    def test_main_list_endpoints(self):
        endpoints = (
            "/api/categories/",
            "/api/products/",
            "/api/suppliers/",
            "/api/inventory/",
        )

        for endpoint in endpoints:
            with self.subTest(endpoint=endpoint):
                self.assertEqual(self.client.get(endpoint).status_code, 200)

    def test_product_creation_creates_initial_inventory(self):
        response = self.client.post(
            "/api/products/",
            {
                "category": self.category.id,
                "name": "Beans",
                "purchase_price": "4.00",
                "selling_price": "5.00",
                "initial_stock": 7,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(
            Inventory.objects.get(product_id=response.data["id"]).quantity,
            7,
        )

    def test_stock_update_endpoint_increases_and_decreases_stock(self):
        increase_response = self.client.post(
            f"/api/inventory/{self.inventory.id}/update-stock/",
            {"action": "INCREASE", "amount": 2},
            format="json",
        )
        decrease_response = self.client.post(
            f"/api/inventory/{self.inventory.id}/update-stock/",
            {"action": "DECREASE", "amount": 1},
            format="json",
        )

        self.assertEqual(increase_response.status_code, 200)
        self.assertEqual(increase_response.data["inventory"]["quantity"], 7)
        self.assertEqual(decrease_response.status_code, 200)
        self.assertEqual(decrease_response.data["inventory"]["quantity"], 6)

    def test_stock_update_endpoint_rejects_invalid_changes(self):
        invalid_amount_response = self.client.post(
            f"/api/inventory/{self.inventory.id}/update-stock/",
            {"action": "INCREASE", "amount": 0},
            format="json",
        )
        insufficient_stock_response = self.client.post(
            f"/api/inventory/{self.inventory.id}/update-stock/",
            {"action": "DECREASE", "amount": 6},
            format="json",
        )

        self.assertEqual(invalid_amount_response.status_code, 400)
        self.assertEqual(insufficient_stock_response.status_code, 400)
        self.inventory.refresh_from_db()
        self.assertEqual(self.inventory.quantity, 5)

    def test_ai_endpoint_logs_errors_and_returns_safe_message(self):
        with patch("ShopInventory.views.client") as mock_client:
            mock_client.chat.completions.create.side_effect = RuntimeError(
                "provider error with sensitive details"
            )
            with self.assertLogs("ShopInventory.views", level="ERROR") as logs:
                response = self.client.post(
                    "/api/ai-conversation/",
                    {"message": "Hello"},
                    format="json",
                )

        self.assertEqual(response.status_code, 500)
        self.assertEqual(
            response.data,
            {"error": "Unable to process your request right now."},
        )
        self.assertIn("provider error with sensitive details", logs.output[0])


class AiDatabaseContextCacheTests(TestCase):
    def setUp(self):
        category = Category.objects.create(name="Food")
        product = Product.objects.create(
            category=category,
            name="Rice",
            purchase_price="10.00",
            selling_price="12.00",
        )
        Inventory.objects.create(product=product, quantity=5)

    @override_settings(
        CACHES={
            "default": {
                "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
            }
        }
    )
    def test_database_context_is_reused_from_cache(self):
        from django.core.cache import cache

        cache.clear()

        with self.assertNumQueries(2):
            first_context = _fetch_db_context("show products")

        with self.assertNumQueries(0):
            second_context = _fetch_db_context("show products")

        self.assertEqual(second_context, first_context)
