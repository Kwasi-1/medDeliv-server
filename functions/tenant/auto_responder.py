"""
Auto Chat Responder
Generates dynamic, product-aware replies and basic negotiation for store chats.
"""
from __future__ import annotations
import json
import re
from dataclasses import dataclass
from typing import Optional, Dict, Any
from decimal import Decimal, ROUND_HALF_UP

from helpers.extensions.database import db
from models.chat import Conversation
from models.operations import Product


@dataclass
class NegotiationPolicy:
    """Store-defined negotiation rules. All values must be configured by the store."""
    enabled: bool
    min_discount_percent: float  # minimum discount to offer
    max_discount_percent: float  # maximum discount allowed
    floor_price_percent: float  # lowest price allowed as % of base price


@dataclass
class KnowledgePolicy:
    use_description: bool = True
    tags_boost: bool = True
    key_facts: Optional[list[str]] = None


@dataclass
class ResponderConfig:
    tone: str = "friendly"  # friendly | professional
    greeting: Optional[str] = None
    negotiation: Optional[NegotiationPolicy] = None  # None means negotiation disabled
    knowledge: Optional[KnowledgePolicy] = None

    def __post_init__(self):
        if self.knowledge is None:
            self.knowledge = KnowledgePolicy()


class AutoResponder:
    """Generates dynamic replies based on product details and store policy."""

    @staticmethod
    def _parse_config(config_str: Optional[str]) -> ResponderConfig:
        if not config_str:
            return ResponderConfig()
        try:
            raw = json.loads(config_str)
        except Exception:
            return ResponderConfig()

        # Negotiation: only enabled if store has explicitly configured it with all required values
        negotiation: Optional[NegotiationPolicy] = None
        neg = raw.get("negotiation")
        if neg and isinstance(neg, dict) and neg.get("enabled"):
            # All values must be provided by the store - no defaults
            try:
                negotiation = NegotiationPolicy(
                    enabled=True,
                    min_discount_percent=float(neg["minDiscountPercent"]),
                    max_discount_percent=float(neg["maxDiscountPercent"]),
                    floor_price_percent=float(neg["floorPricePercent"]),
                )
            except (KeyError, TypeError, ValueError):
                # Missing or invalid values: negotiation stays disabled
                negotiation = None

        # Knowledge
        know = raw.get("knowledge", {})
        knowledge = KnowledgePolicy(
            use_description=bool(know.get("useDescription", True)),
            tags_boost=bool(know.get("tagsBoost", True)),
            key_facts=know.get("keyFacts") or None,
        )
        return ResponderConfig(
            tone=str(raw.get("tone", "friendly")),
            greeting=raw.get("greeting"),
            negotiation=negotiation,
            knowledge=knowledge,
        )

    @staticmethod
    def _fmt_currency(amount: Decimal, currency: str = "GHS") -> str:
        q = amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        return f"{currency} {q}"

    @classmethod
    def generate_reply(cls, conversation: Conversation, user_message: str) -> Optional[str]:
        # Ensure product exists
        product: Optional[Product] = conversation.product
        if not product:
            return None

        # Load config from store
        store = conversation.store
        config = cls._parse_config(getattr(store, "autoResponderConfig", None))

        base_price = Decimal(str(product.price))
        tags: list = list(product.tags) if product.tags is not None else []  # type: ignore[arg-type]
        name = product.name
        qty = int(str(product.quantity or 0))
        min_qty = int(str(product.minOrderQuantity or 1))
        max_qty = int(str(product.maxOrderQuantity or 0)) if product.maxOrderQuantity is not None else None
        category = product.category.value if product.category is not None else None

        # Build knowledge snippet
        knowledge_bits = []
        knowledge = config.knowledge or KnowledgePolicy()
        if knowledge.use_description and product.description is not None:
            # Short summary from description
            desc = re.sub(r"\s+", " ", str(product.description)).strip()
            knowledge_bits.append(desc[:180] + ("..." if len(desc) > 180 else ""))
        if knowledge.tags_boost and tags:
            knowledge_bits.append(f"Tags: {', '.join(tags[:6])}")
        if knowledge.key_facts:
            knowledge_bits.extend(knowledge.key_facts[:4])
        
        # Availability response
        msg_lower = user_message.lower()
        if any(k in msg_lower for k in ["available", "in stock", "stock", "have this", "do you have"]):
            if qty > 0:
                availability = f"Yes, {name} is currently in stock (qty: {qty})."
            else:
                availability = f"{name} is currently sold out. We can notify you when restocked."
            order_limits = f"Minimum order {min_qty}" + (f", maximum {max_qty}" if max_qty else "")
            details = (" ".join(knowledge_bits)).strip()
            return f"{availability} {order_limits}. Price is {cls._fmt_currency(base_price)}. {details}"

        # Price/discount negotiation - only if store has configured a negotiation policy
        price_intent_keywords = ["price", "discount", "lowest", "reduce", "offer", "can you do", "less", "cheaper"]
        if any(k in msg_lower for k in price_intent_keywords) and config.negotiation is not None:
            neg = config.negotiation
            # Extract numeric offer if present
            numbers = re.findall(r"\b(\d+(?:\.\d{1,2})?)\b", msg_lower)
            buyer_offer: Optional[Decimal] = None
            if numbers:
                try:
                    buyer_offer = Decimal(numbers[-1])
                except Exception:
                    buyer_offer = None

            floor_price = (base_price * Decimal(neg.floor_price_percent / 100.0)).quantize(Decimal("0.01"))
            min_discount_price = (base_price * Decimal((100.0 - neg.min_discount_percent) / 100.0)).quantize(Decimal("0.01"))
            max_discount_price = (base_price * Decimal((100.0 - neg.max_discount_percent) / 100.0)).quantize(Decimal("0.01"))

            if buyer_offer is not None:
                # If buyer offer below floor, counter at floor
                if buyer_offer < floor_price:
                    return (
                        f"Thanks for your offer. I can't go that low."
                        f"Best I can do is {cls._fmt_currency(floor_price)} on {name}."
                    )
                # If buyer offer within acceptable range, accept or slight counter
                if buyer_offer <= max_discount_price:
                    return (
                        f"We can agree on {cls._fmt_currency(buyer_offer)} for {name}. "
                        f"Let me know your preferred quantity (min {min_qty})."
                    )
                # Otherwise counter with min discount
                return (
                    f"I can offer {cls._fmt_currency(min_discount_price)} (a {neg.min_discount_percent:.0f}% discount). "
                    f"Does that work for you?"
                )
            else:
                # No explicit offer; proactively offer min discount
                return (
                    f"{name} is {cls._fmt_currency(base_price)}. "
                    f"If you're getting {min_qty}+ units, I can offer {neg.min_discount_percent:.0f}% off: "
                    f"{cls._fmt_currency(min_discount_price)}."
                )

        # General Q&A fallback
        details = (" ".join(knowledge_bits)).strip()
        tone_prefix = "Sure - " if config.tone == "friendly" else "Certainly. "
        limit_line = f"Minimum order {min_qty}" + (f", maximum {max_qty}" if max_qty else "")
        return (
            f"{tone_prefix}Here are details for {name} ({category}): {details} "
            f"Price: {cls._fmt_currency(base_price)}. {limit_line}."
        )

    @classmethod
    def create_system_reply(cls, conversation: Conversation, content: str, responder_name: Optional[str] = None) -> Dict[str, Any]:
        """Persist a system message reply in DB and return serialized data."""
        from models.chat import ChatMessage
        message = ChatMessage(**{
            "conversationID": conversation.id,
            "senderID": None,
            "content": (f"{responder_name}: {content}" if responder_name else content)[:2000],
            "messageType": "system",
            "attachments": None,
            "isSystemMessage": True,
        })
        db.session.add(message)
        # Update conversation
        from datetime import datetime as dt
        conversation.lastMessageAt = dt.utcnow()  # type: ignore[assignment]
        # Bot reply increases buyer's unread count (buyer is recipient)
        conversation.buyerUnreadCount = (conversation.buyerUnreadCount or 0) + 1  # type: ignore[assignment]
        conversation.isSellerArchived = False  # type: ignore[assignment]
        db.session.commit()
        return message.to_dict()
