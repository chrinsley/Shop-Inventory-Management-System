from rest_framework.decorators import api_view
from rest_framework import viewsets
from rest_framework.permissions import AllowAny
from django.db import transaction
from django.db.models import Value
from django.db.models.functions import Coalesce
from django.shortcuts import get_object_or_404
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework.generics import ListAPIView
from .serializer import InventorySerializer, StockUpdateSerializer
from .models import Category, Product, Supplier, Inventory
from .serializer import (
    CategorySerializer,
    ProductSerializer,
    SupplierSerializer,
    InventorySerializer,
    StockUpdateSerializer
)
from rest_framework.views import APIView
from rest_framework.exceptions import ValidationError
from rest_framework import status
from rest_framework.response import Response
import logging
import json
from groq import Groq
import os
from dotenv import load_dotenv
from upstash_redis import Redis

load_dotenv()
redis = Redis(
    url=os.getenv("UPSTASH_REDIS_REST_URL"),
    token=os.getenv("UPSTASH_REDIS_REST_TOKEN")
)



logger = logging.getLogger(__name__)

api_key = os.getenv("_API_KEY")

client = Groq(
    api_key=api_key,
)

# ── Standard CRUD viewsets ────────────────────────────────────────────────────

class CategoryViewSet(viewsets.ModelViewSet):
    queryset = Category.objects.all()
    serializer_class = CategorySerializer


class ProductViewSet(viewsets.ModelViewSet):

    queryset = Product.objects.select_related("category").all()
    serializer_class = ProductSerializer

    @transaction.atomic
    def perform_create(self, serializer):

        # Get the initial quantity entered by the user
        initial_stock = serializer.validated_data.pop(
            "initial_stock",
            0
        )

        # Create the product
        product = serializer.save()

        # Create its inventory with the correct quantity
        Inventory.objects.create(
            product=product,
            quantity=initial_stock
        )


class SupplierViewSet(viewsets.ModelViewSet):
    permission_classes = [AllowAny]
    queryset = Supplier.objects.all()
    serializer_class = SupplierSerializer


class InventoryListAPIView(ListAPIView):
    queryset = Inventory.objects.select_related("product").all()
    serializer_class = InventorySerializer
   

class UpdateInventoryStockAPIView(APIView):
    def post(self, request, pk):

        # 1. Retrieve inventory
        inventory = get_object_or_404(
            Inventory,
            pk=pk
        )

        # 2. Validate request data
        serializer = StockUpdateSerializer(
            data=request.data
        )

        serializer.is_valid(raise_exception=True)

        action = serializer.validated_data["action"]
        amount = serializer.validated_data["amount"]

        try:

            # 3. Increase or decrease stock
            if action == "INCREASE":

                inventory.increase_stock(amount)

            elif action == "DECREASE":

                inventory.decrease_stock(amount)

            # 4. Return updated inventory
            return Response({
                "message": "Inventory updated successfully.",
                "inventory": InventorySerializer(
                    inventory
                ).data
            }, status=status.HTTP_200_OK)

        except DjangoValidationError as e:

            raise ValidationError({
                "error": e.messages
            })

# ── Database context helpers ──────────────────────────────────────────────────

def _fetch_db_context(question: str) -> str:
    """
    Decide which tables are relevant to the question and fetch a concise
    JSON snapshot to pass to the LLM as context.

    Returns an empty string when the question seems unrelated to the database.
    """
    q = question.lower()

    # Keywords that suggest each domain
    wants_products  = any(w in q for w in ["product", "item", "stock", "price", "inventory", "sku"])
    wants_categories = any(w in q for w in ["category", "categories", "type", "group"])
    wants_suppliers  = any(w in q for w in ["supplier", "vendor", "supply", "manufacturer", "contact"])

    if not (wants_products or wants_categories or wants_suppliers):
        return ""   # Not a DB question — let the LLM answer from its own knowledge

    parts = []

    if wants_categories or wants_products:
        cats = list(Category.objects.values("id", "name"))
        if cats:
            parts.append(f"Categories ({len(cats)} total):\n" + json.dumps(cats, default=str))

    if wants_products:
        products = list(
            Product.objects
            .select_related("category")
            .annotate(stock=Coalesce("inventory__quantity", Value(0)))
            .values("id", "name", "selling_price", "stock", "category__name")
            [:50]   # cap to avoid huge prompts
        )
        if products:
            parts.append(f"Products ({len(products)} shown, may be truncated):\n" + json.dumps(products, default=str))

    if wants_suppliers:
        suppliers = list(Supplier.objects.values("id", "name", "email", "phone")[:30])
        if suppliers:
            parts.append(f"Suppliers ({len(suppliers)} shown):\n" + json.dumps(suppliers, default=str))

    return "\n\n".join(parts)


def _build_prompt(question: str, db_context: str) -> str:
    """Combine the user question with optional DB context into a final prompt."""
    if db_context:
        return (
            "You are a helpful assistant for an inventory management system. "
            "Answer the user's question using ONLY the database records provided below. "
            "Be concise and accurate. If the answer is not in the data, say so clearly.\n\n"
            f"--- DATABASE RECORDS ---\n{db_context}\n--- END RECORDS ---\n\n"
            f"User question: {question}"
        )
    else:
        return (
            "You are a helpful general-purpose assistant. "
            "Answer the following question to the best of your ability.\n\n"
            f"User question: {question}"
        )


# ── AI conversation endpoint ──────────────────────────────────────────────────

@api_view(["POST"])
def AiConversation(request):

    question = (request.data.get("message") or "").strip()
    conversation_id = request.data.get("conversation_id")

    if not question:
        return Response(
            {"error": "message is required"},
            status=status.HTTP_400_BAD_REQUEST
        )

    if not conversation_id:
        return Response(
            {"error": "conversation_id is required"},
            status=status.HTTP_400_BAD_REQUEST
        )

    try:
        # 1. Create a unique Redis key for this conversation
        user_id = (
            request.user.pk
            if request.user.is_authenticated
            else "anonymous"
        )

        redis_key = f"chat:{user_id}:{conversation_id}"

        # 2. Retrieve previous conversation history
        stored_history = redis.get(redis_key)

        if stored_history:
            history = json.loads(stored_history)
        else:
            history = []

        # 3. Fetch database context
        db_context = _fetch_db_context(question)

        # 4. Build system prompt
        system_prompt = _build_prompt(question, db_context)

        # 5. Build messages for Groq
        messages = [
            {
                "role": "system",
                "content": (
                    "You are an inventory management assistant. "
                    "Use the supplied database records for inventory "
                    "questions. If the records do not contain the answer, "
                    "say so clearly."
                )
            }
        ]

        # Add previous conversation
        messages.extend(history)

        # Add current question
        messages.append({
            "role": "user",
            "content": system_prompt
        })

        # 6. Call Groq
        chat_completion = client.chat.completions.create(
            messages=messages + history,
            model="openai/gpt-oss-20b",
        )

        answer = chat_completion.choices[0].message.content

        # 7. Save current conversation
        history.append({
            "role": "user",
            "content": question
        })

        history.append({
            "role": "assistant",
            "content": answer
        })

        # Keep only the latest 20 messages
        history = history[-20:]

        # 8. Save history in Redis for 24 hours
        redis.set(
            redis_key,
            json.dumps(history),
            ex=86400
        )

        return Response({
            "message": answer,
            "conversation_id": conversation_id,
            "used_db_context": bool(db_context)
        }, status=status.HTTP_200_OK)

    except Exception:
        logger.exception("AI conversation request failed")

        return Response(
            {"error": "Unable to process your request right now."},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )
