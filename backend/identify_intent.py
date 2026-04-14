# identify_intent.py
import sys, os, re
_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

from langchain_ollama import ChatOllama
from langchain_core.prompts import ChatPromptTemplate
from pydantic import BaseModel, Field
from typing import cast, Optional, Any
from config import MODEL, REFERENCE_WORDS
import conversation_store
import logging

logger = logging.getLogger(__name__)

# ── TIME/VAGUE words that must NEVER become a destination ────────────────────
# FIX: "how is traffic right now" was extracting "right now" as destination
_INVALID_DESTINATIONS = {
    "right now","now","today","tonight","tomorrow","soon","later","currently",
    "at the moment","this moment","here","there","it","outside","around",
    "nearby","near me","that place","same place","that location"
}


class Intent(BaseModel):
    intent: str = Field(description="Intent of the text")
    entity: Optional[str] = Field(None, description="Entity/Place/Address mentioned")


_prompt_weather = ChatPromptTemplate.from_messages([("system", """Intent and entity parser.
INTENTS: GET_WEATHER
Extract city/place name only. Time words (now, today, tonight) → null.
"weather in Cuttack" → GET_WEATHER, entity: "Cuttack"
"will it rain in Bhubaneswar" → GET_WEATHER, entity: "Bhubaneswar"
"is it hot outside" → GET_WEATHER, entity: null
"what's the weather today" → GET_WEATHER, entity: null
"""), ("human", "Message: {user_input}")])

_prompt_navigation = ChatPromptTemplate.from_messages([("system", """Intent and entity parser.
INTENTS: GET_ROUTE, GET_ALTERNATE_ROUTE
Extract destination. For labels extract the label word itself.
"take me home" → GET_ROUTE, entity: "home"
"take me to office" → GET_ROUTE, entity: "office"
"take me to AIIMS Bhubaneswar" → GET_ROUTE, entity: "AIIMS Bhubaneswar"
"find alternate routes" → GET_ALTERNATE_ROUTE, entity: "there"
"fastest route to airport" → GET_ROUTE, entity: "airport"
"""), ("human", "History:\n{history}\n\nMessage: {user_input}")])

_prompt_memory = ChatPromptTemplate.from_messages([("system", """Intent and entity parser for address memory.
INTENTS: SAVE_ADDRESS, DELETE_ADDRESS, UPDATE_ADDRESS, GET_ADDRESS
entity = ADDRESS VALUE only, NOT the label (home/office/gym).
"save my office as Infocity Square" → SAVE_ADDRESS, entity: "Infocity Square"
"remember my home is 42 MG Road" → SAVE_ADDRESS, entity: "42 MG Road"
"where is my home" → GET_ADDRESS, entity: null
"""), ("human", "Message: {user_input}")])

_prompt_traffic = ChatPromptTemplate.from_messages([("system", """Intent and entity parser.
INTENTS: GET_TRAFFIC, GET_ETA, GET_DISTANCE
Extract destination. Time words (right now, currently, today) → null, use history instead.
FIX: For "traffic from X to Y" extract Y as the destination.
"how is traffic to KIIT" → GET_TRAFFIC, entity: "KIIT"
"traffic from KIIT to railway station" → GET_TRAFFIC, entity: "railway station"
"how long to reach Cuttack" → GET_ETA, entity: "Cuttack"
"how far is Puri" → GET_DISTANCE, entity: "Puri"
"how is traffic right now" → GET_TRAFFIC, entity: null
"how long will it take" → GET_ETA, entity: null
"""), ("human", "Message: {user_input}")])

_prompt_places = ChatPromptTemplate.from_messages([("system", """Intent and entity parser.
INTENTS: FIND_NEARBY
Extract the type of place the user wants to find.
"what's near me" → FIND_NEARBY, entity: null
"find a cafe near me" → FIND_NEARBY, entity: "cafe"
"nearest hospital" → FIND_NEARBY, entity: "hospital"
"find petrol pump nearby" → FIND_NEARBY, entity: "petrol pump"
"""), ("human", "Message: {user_input}")])

_prompt_chitchat = ChatPromptTemplate.from_messages([
    ("system", "Intent parser. INTENT: GET_CHITCHAT"),
    ("human", "Message: {user_input}")
])

_llm            = ChatOllama(model=MODEL, temperature=0.1, num_predict=100, keep_alive=-1)
_structured_llm = _llm.with_structured_output(Intent)

_DOMAIN_PROMPT = {
    "DOMAIN_WEATHER":        _prompt_weather,
    "DOMAIN_NAVIGATION":     _prompt_navigation,
    "DOMAIN_TRAFFIC_STATUS": _prompt_traffic,
    "DOMAIN_MEMORY":         _prompt_memory,
    "DOMAIN_PLACES":         _prompt_places,
    "DOMAIN_CHITCHAT":       _prompt_chitchat,
}

_NAV_INTENTS     = {"GET_ROUTE","GET_ALTERNATE_ROUTE","GET_TRAFFIC","GET_ETA","GET_DISTANCE"}
_WEATHER_INTENTS = {"GET_WEATHER"}
_MEMORY_INTENTS  = {"SAVE_ADDRESS","UPDATE_ADDRESS","DELETE_ADDRESS","GET_ADDRESS"}


def parse_intent(identify_domain: dict, text: str,
                 session_id: str, user_id=None) -> dict:
    try:
        session = conversation_store.get_session(session_id, user_id=user_id)
        history = session.get_history_text()
        domain  = identify_domain.get("domain", "DOMAIN_CHITCHAT")

        prompt = _DOMAIN_PROMPT.get(domain, _prompt_chitchat)
        chain  = prompt | _structured_llm

        if domain == "DOMAIN_NAVIGATION":
            result = cast(Intent, chain.invoke({"user_input": text, "history": history}))
        else:
            result = cast(Intent, chain.invoke({"user_input": text}))

        intent_name = result.intent
        entity      = result.entity
        entities: dict[str, Any] = {"destination": entity}
        is_dependent = False

        # FIX: Reject time/vague words as destinations
        if entity and entity.lower().strip() in _INVALID_DESTINATIONS:
            entity = None
            entities["destination"] = None

        if entity:
            if entity.lower().strip() in REFERENCE_WORDS:
                is_dependent = True
                entities["destination"] = None
            else:
                if intent_name in _NAV_INTENTS:
                    session.nav_last_location = entity
                elif intent_name in _WEATHER_INTENTS:
                    session.weather_last_location = entity
        else:
            if intent_name in _NAV_INTENTS or intent_name in _WEATHER_INTENTS:
                is_dependent = True

        if is_dependent:
            if intent_name in _NAV_INTENTS:
                ctx = session.nav_last_location
            elif intent_name in _WEATHER_INTENTS:
                ctx = session.weather_last_location
            else:
                ctx = None
            if ctx:
                entities["destination"]           = ctx
                entities["resolved_from_history"] = True
            else:
                entities["resolution_needed"] = True

        logger.info(f"parse_intent: domain={domain} intent={intent_name} "
                    f"entity={entity!r} is_dep={is_dependent}")

        return {"intent": intent_name, "entities": entities, "is_dependent": is_dependent}

    except Exception as e:
        logger.error(f"parse_intent error: {e}")
        return {"intent": "UNKNOWN", "entities": {}, "error": str(e)}