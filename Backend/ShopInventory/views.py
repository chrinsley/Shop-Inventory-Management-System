
import os
import json
import logging

from uuid import UUID

from dotenv import load_dotenv
from groq import Groq
from upstash_redis import Redis

from django.db import transaction
from django.db.models import Value
from django.db.models.functions import Coalesce
from django.shortcuts import get_object_or_404
from django.core.exceptions import ValidationError as DjangoValidationError

from rest_framework.decorators import api_view
from rest_framework import viewsets, status
from rest_framework.permissions import AllowAny
from rest_framework.generics import ListAPIView
from rest_framework.views import APIView
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from .serializer import (
    CategorySerializer,
    ProductSerializer,
    SupplierSerializer,
    InventorySerializer,
    StockUpdateSerializer
)

from .models import (
    Category,
    Product,
    Supplier,
    Inventory
)


# =====================================================
# CONFIGURATION
# =====================================================

load_dotenv()

logger = logging.getLogger(__name__)

# Upstash Redis
redis = Redis(
    url=os.getenv("UPSTASH_REDIS_REST_URL"),
    token=os.getenv("UPSTASH_REDIS_REST_TOKEN")
)

# Groq
api_key = os.getenv("GROQ_API_KEY")

if not api_key:
    raise ValueError("GROQ_API_KEY is missing from environment variables.")

client = Groq(api_key=api_key)


# =====================================================
# REDIS CONFIGURATION
# =====================================================

CONVERSATION_EXPIRY = 86400  # 24 hours

MAX_HISTORY_MESSAGES = 20


def get_conversation_key(user_id, conversation_id):
    """
    Generate a unique Redis key for each user conversation.
    """

    return f"chat:{user_id}:{conversation_id}"


def get_conversation_history(redis_key):
    """
    Retrieve previous conversation messages from Redis.
    """

    stored_history = redis.get(redis_key)

    if stored_history:
        return json.loads(stored_history)

    return []


def save_conversation_history(redis_key, history):
    """
    Save conversation history in Redis with expiration.
    """

    redis.set(
        redis_key,
        json.dumps(history),
        ex=CONVERSATION_EXPIRY
    )


# =====================================================
# STANDARD CRUD VIEWSETS
# =====================================================

class CategoryViewSet(viewsets.ModelViewSet):

    queryset = Category.objects.all()

    serializer_class = CategorySerializer


class ProductViewSet(viewsets.ModelViewSet):

    queryset = Product.objects.select_related("category").all()

    serializer_class = ProductSerializer

    @transaction.atomic
    def perform_create(self, serializer):

        initial_stock = serializer.validated_data.pop(
            "initial_stock",
            0
        )

        product = serializer.save()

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


# =====================================================
# UPDATE INVENTORY STOCK
# =====================================================

class UpdateInventoryStockAPIView(APIView):

    def post(self, request, pk):

        inventory = get_object_or_404(
            Inventory,
            pk=pk
        )

        serializer = StockUpdateSerializer(
            data=request.data
        )

        serializer.is_valid(raise_exception=True)

        action = serializer.validated_data["action"]

        amount = serializer.validated_data["amount"]

        try:

            if action == "INCREASE":

                inventory.increase_stock(amount)

            elif action == "DECREASE":

                inventory.decrease_stock(amount)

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


# =====================================================
# DATABASE CONTEXT HELPERS
# =====================================================

def _fetch_db_context(question: str) -> str:

    q = question.lower()

    wants_products = any(
        word in q for word in [
            "product",
            "item",
            "stock",
            "price",
            "inventory",
            "sku"
        ]
    )

    wants_categories = any(
        word in q for word in [
            "category",
            "categories",
            "type",
            "group"
        ]
    )

    wants_suppliers = any(
        word in q for word in [
            "supplier",
            "vendor",
            "supply",
            "manufacturer",
            "contact"
        ]
    )

    if not (
        wants_products
        or wants_categories
        or wants_suppliers
    ):

        return ""

    parts = []

    # Categories
    if wants_categories or wants_products:

        cats = list(
            Category.objects.values(
                "id",
                "name"
            )
        )

        if cats:

            parts.append(
                f"Categories ({len(cats)} total):\n"
                + json.dumps(cats, default=str)
            )

    # Products
    if wants_products:

        products = list(

            Product.objects
            .select_related("category")
            .annotate(
                stock=Coalesce(
                    "inventory__quantity",
                    Value(0)
                )
            )
            .values(
                "id",
                "name",
                "selling_price",
                "stock",
                "category__name"
            )[:50]

        )

        if products:

            parts.append(
                f"Products ({len(products)} shown):\n"
                + json.dumps(products, default=str)
            )

    # Suppliers
    if wants_suppliers:

        suppliers = list(

            Supplier.objects.values(
                "id",
                "name",
                "email",
                "phone"
            )[:30]

        )

        if suppliers:

            parts.append(
                f"Suppliers ({len(suppliers)} shown):\n"
                + json.dumps(suppliers, default=str)
            )

    return "\n\n".join(parts)


# =====================================================
# AI SYSTEM PROMPT
# =====================================================

def _build_system_prompt(db_context: str):

    base_prompt = """
You are a helpful AI assistant for an inventory management system.

You can help users with:

1. Products
2. Inventory
3. Stock quantities
4. Categories
5. Suppliers
6. General questions

IMPORTANT RULES:

- Be friendly and professional.
- Remember the previous conversation messages provided to you.
- Understand follow-up questions using previous messages.
- When database records are provided, use ONLY those records
  for factual inventory answers.
- Never invent product quantities, prices or supplier details.
- If information is missing, clearly explain that.
- Do not ask users to execute SQL queries.
"""

    if db_context:

        base_prompt += f"""

DATABASE RECORDS:

{db_context}

Use these records to answer the user's current inventory question.
"""

    else:

        base_prompt += """

No database records have been provided for this question.

Answer general questions normally.
Do not invent inventory information.
"""

    return base_prompt


# =====================================================
# AI CONVERSATION ENDPOINT WITH REDIS MEMORY
# =====================================================

@api_view(["POST"])
def AiConversation(request):

    """
    POST /api/ai/chat/

    Request:

    {
        "conversation_id": "uuid",
        "message": "How many products do I have?"
    }

    Response:

    {
        "conversation_id": "uuid",
        "message": "You have 25 products.",
        "used_db_context": true
    }
    """

    # -------------------------------------------------
    # 1. Get request data
    # -------------------------------------------------

    question = (
        request.data.get("message") or ""
    ).strip()

    conversation_id = request.data.get(
        "conversation_id"
    )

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

    # Validate UUID
    try:

        conversation_id = str(
            UUID(str(conversation_id))
        )

    except (ValueError, TypeError, AttributeError):

        return Response(
            {"error": "Invalid conversation_id. A UUID is required."},
            status=status.HTTP_400_BAD_REQUEST
        )

    # -------------------------------------------------
    # 2. Identify user
    # -------------------------------------------------

    if not request.user.is_authenticated:

        return Response(
            {"error": "Authentication required."},
            status=status.HTTP_401_UNAUTHORIZED
        )

    user_id = request.user.pk

    # Create Redis key
    redis_key = get_conversation_key(
        user_id,
        conversation_id
    )

    try:

        # -------------------------------------------------
        # 3. Retrieve previous conversation
        # -------------------------------------------------

        history = get_conversation_history(
            redis_key
        )

        # -------------------------------------------------
        # 4. Fetch database context
        # -------------------------------------------------

        db_context = _fetch_db_context(
            question
        )

        # -------------------------------------------------
        # 5. Create system prompt
        # -------------------------------------------------

        system_prompt = _build_system_prompt(
            db_context
        )

        # -------------------------------------------------
        # 6. Build messages
        # -------------------------------------------------

        messages = [

            {
                "role": "system",
                "content": system_prompt
            }

        ]

        # Add previous conversation
        messages.extend(history)

        # Add current user question
        messages.append({

            "role": "user",

            "content": question

        })

        # -------------------------------------------------
        # 7. Send conversation to Groq
        # -------------------------------------------------

        chat_completion = client.chat.completions.create(

            messages=messages,

            model="openai/gpt-oss-20b",

            temperature=0.3,

        )

        answer = (
            chat_completion.choices[0].message.content
            or ""
        )

        # -------------------------------------------------
        # 8. Update conversation history
        # -------------------------------------------------

        history.append({

            "role": "user",

            "content": question

        })

        history.append({

            "role": "assistant",

            "content": answer

        })

        # Keep latest 20 messages
        history = history[-MAX_HISTORY_MESSAGES:]

        # -------------------------------------------------
        # 9. Save history to Redis
        # -------------------------------------------------

        save_conversation_history(
            redis_key,
            history
        )

        # -------------------------------------------------
        # 10. Return response
        # -------------------------------------------------

        return Response({

            "conversation_id": conversation_id,

            "message": answer,

            "used_db_context": bool(db_context),

            "history_messages": len(history)

        }, status=status.HTTP_200_OK)

    except Exception:

        logger.exception(
            "AI conversation request failed"
        )

        return Response(
            {
                "error": "Unable to process your request right now."
            },
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )


# =====================================================
# DELETE CONVERSATION
# =====================================================

@api_view(["DELETE"])
def DeleteConversation(request, conversation_id):

    """
    DELETE /api/ai/chat/<conversation_id>/

    Delete the current user's conversation from Redis.
    """

    if not request.user.is_authenticated:

        return Response(
            {"error": "Authentication required."},
            status=status.HTTP_401_UNAUTHORIZED
        )

    try:

        conversation_id = str(
            UUID(str(conversation_id))
        )

    except (ValueError, TypeError, AttributeError):

        return Response(
            {"error": "Invalid conversation ID."},
            status=status.HTTP_400_BAD_REQUEST
        )

    try:

        redis_key = get_conversation_key(
            request.user.pk,
            conversation_id
        )

        redis.delete(redis_key)

        return Response(
            {"message": "Conversation deleted successfully."},
            status=status.HTTP_200_OK
        )

    except Exception:

        logger.exception(
            "Failed to delete conversation"
        )

        return Response(
            {"error": "Unable to delete conversation."},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )
