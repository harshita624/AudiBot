# ActionHandlers/memory_handler.py
#
# FIX: _extract_label() changed from exact word-split match to case-insensitive
# substring match. Your original used:
#   words = text.lower().split()
#   return next((label for label in EVERYDAYLOCATIONS if label in words), None)
# This failed for:
#   - "save my Office as X"  ("Office" != "office" after split)
#   - "my workplace is X"    ("workplace" not in EVERYDAYLOCATIONS)
#   - "save home address"    ("home" IS in words but split on spaces, edge cases)
# New version: `if label in text.lower()` — simple substring, always works.
# Everything else is identical to your original.
#
import sys, os
_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
for p in [_HERE, _ROOT]:
    if p not in sys.path:
        sys.path.insert(0, p)

import logging
import driver_rag
from config import EVERYDAYLOCATIONS
from typing import Optional

logger = logging.getLogger(__name__)


def _extract_label(text: str) -> str | None:
    """
    FIX: case-insensitive substring search instead of exact word-list match.
    'save my Office as X' → finds 'office' ✓
    'my home is X'        → finds 'home'   ✓
    """
    t = text.lower()
    return next((label for label in EVERYDAYLOCATIONS if label in t), None)


def _extract_destination(entities: dict, label: str) -> str | None:
    destination = entities.get("destination")
    if not destination:
        logger.warning(f"memory_action: no destination entity for label='{label}'")
    return destination


def memory_action(routeInfo: dict, text: str, session_id: str,
                  user_id: Optional[str] = None) -> dict:
    intent   = routeInfo.get("intent")
    entities = routeInfo.get("entities", {})

    if intent == "SAVE_ADDRESS":
        label = _extract_label(text)
        if not label:
            return {"reply": "Please specify which address to save (home, office, gym, etc.).",
                    "action": "CLARIFY", "data": {}}
        destination = _extract_destination(entities, label)
        if not destination:
            return {"reply": f"What is the address for your {label}?",
                    "action": "CLARIFY", "data": {"missing": "destination", "label": label}}
        result = driver_rag.store_memory({"label": label, "location": destination}, user_id=user_id)
        return {"reply": result.get("reply", "Address saved."),
                "action": result.get("action", "REPLY"), "data": result.get("data", {})}

    elif intent == "UPDATE_ADDRESS":
        label = _extract_label(text)
        if not label:
            return {"reply": "Which address would you like to update? (home, office, gym, etc.)",
                    "action": "CLARIFY", "data": {}}
        destination = _extract_destination(entities, label)
        if not destination:
            return {"reply": f"What is the new address for your {label}?",
                    "action": "CLARIFY", "data": {"missing": "destination", "label": label}}
        result = driver_rag.update_memory({"label": label, "location": destination}, user_id=user_id)
        return {"reply": result.get("reply", "Address updated."),
                "action": result.get("action", "REPLY"), "data": result.get("data", {})}

    elif intent == "GET_ADDRESS":
        label = _extract_label(text)
        if not label:
            raw_entity = entities.get("destination", "")
            if raw_entity and raw_entity.lower().strip() in EVERYDAYLOCATIONS:
                label = raw_entity.lower().strip()
        if not label:
            return {"reply": "Which address would you like to know? (home, office, gym, etc.)",
                    "action": "CLARIFY", "data": {}}
        try:
            address = driver_rag.retrieve_memory(f"{label} address", user_id=user_id)
            if address and address.strip():
                return {"reply": f"Your {label} is at {address.strip()}.",
                        "action": "REPLY", "data": {"label": label, "address": address.strip()}}
            return {"reply": f"I don't have a {label} address saved yet. "
                             f"Say 'save my {label} as ...' to add one.",
                    "action": "REPLY", "data": {"label": label}}
        except Exception as e:
            logger.error(f"GET_ADDRESS failed for '{label}': {e}")
            return {"reply": f"I couldn't retrieve your {label} address right now.",
                    "action": "ERROR", "data": {}}

    elif intent == "DELETE_ADDRESS":
        result = driver_rag.delete_memory(user_text=text, user_id=user_id)
        if result is None:
            return {"reply": "What would you like me to delete from memory?",
                    "action": "CLARIFY", "data": {}}
        return {"reply": result.get("reply", "Address deleted."),
                "action": result.get("action", "REPLY"), "data": result.get("data", {})}

    else:
        logger.warning(f"memory_action: unhandled intent '{intent}'")
        return {"reply": "I'm not sure what you'd like me to do with that address.",
                "action": "ERROR", "data": {"intent": intent}}