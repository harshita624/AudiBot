"""
main.py — async pipeline orchestrator
"""
import sys, os
_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import logging
from identify_domain import parse_domain
from identify_intent import parse_intent
from perform_action import perform_action
import conversation_store
from typing import Optional

logger = logging.getLogger(__name__)

# Words that mean "yes, do what you just offered"
_AFFIRMATIVE = {
    "yes", "yeah", "yep", "yup", "sure", "ok", "okay", "alright",
    "go", "navigate", "navigate there", "navigate me there",
    "yes navigate me there", "take me there", "yes please", "please",
    "do it", "proceed", "confirm"
}


def _is_affirmative(text: str) -> bool:
    return text.lower().strip().rstrip("!?.") in _AFFIRMATIVE


async def handle_user_input(
    user_text: str,
    session_id: str,
    latitude: Optional[float] = None,
    longitude: Optional[float] = None,
    user_id: Optional[str] = None
) -> dict:
    try:
        state = conversation_store.get_session(session_id, user_id=user_id)

        # FIX: If user says yes/navigate and we have a pending destination,
        # treat it as a navigation request directly — skip LLM domain/intent.
        if _is_affirmative(user_text) and state.pending_destination:
            dest = state.pending_destination
            state.pending_destination = None
            logger.info(f"[MAIN] Affirmative → navigating to pending: {dest!r}")

            user_location = {}
            if latitude is not None and longitude is not None:
                user_location = {"latitude": latitude, "longitude": longitude}

            from ActionHandlers import navigation_handler
            result = navigation_handler.navigation_action(
                routeInfo={
                    "intent": "GET_ROUTE",
                    "entities": {"destination": dest},
                    "is_dependent": False,
                    "user_location": user_location,
                },
                session_id=session_id,
                user_id=user_id,
            )
            return result

        # Normal pipeline
        # 1. Domain
        domain_result = parse_domain(user_text)
        domain        = str(domain_result.get("domain", "DOMAIN_CHITCHAT"))
        logger.info(f"[DOMAIN] {domain!r} for {user_text!r}")

        # 2. Intent
        routeInfo = parse_intent(
            identify_domain=domain_result,
            text=user_text,
            session_id=session_id,
            user_id=user_id
        )

        # 3. GPS
        if latitude is not None and longitude is not None:
            routeInfo["user_location"] = {"latitude": latitude, "longitude": longitude}

        # 4. Action
        _reply = perform_action(
            routeInfo=routeInfo,
            domain=domain,
            original_text=user_text,
            session_id=session_id,
            user_id=user_id
        )

        logger.info(f"[ACTION] {_reply}")

        # 5. Normalise
        if not isinstance(_reply, dict):
            return {"reply": str(_reply)}
        if "reply" not in _reply or _reply["reply"] is None:
            return {"reply": "Something went wrong.", "action": "ERROR", "data": {}}

        return _reply

    except Exception as e:
        logger.exception(f"[MAIN] Unhandled exception: {e}")
        return {"reply": f"Something went wrong: {e}"}