# identify_domain.py
# FIX: Better handling of followup context queries like "how is traffic there"
import sys, os, re
_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

from langchain_ollama import ChatOllama
from langchain_core.prompts import ChatPromptTemplate
from config import MODEL
from pydantic import BaseModel, Field
from typing import cast, Literal


class Domain(BaseModel):
    domain: Literal[
        "DOMAIN_WEATHER", "DOMAIN_NAVIGATION", "DOMAIN_TRAFFIC_STATUS",
        "DOMAIN_MEMORY", "DOMAIN_PLACES", "DOMAIN_CHITCHAT"
    ] = Field(description="Domain that best matches the user message")


_prompt = ChatPromptTemplate.from_messages([
    ("system", """Domain classifier for a driving assistant. Return ONLY the label.

DOMAIN_WEATHER        — weather, temperature, rain, hot outside, cold outside, sunny, forecast, humidity
DOMAIN_NAVIGATION     — directions, route, navigate, take me to, take me home, go to, find alternate route
DOMAIN_TRAFFIC_STATUS — traffic, how long to reach, how far, ETA, distance to, congestion, delay
DOMAIN_MEMORY         — save/remember/forget/delete/update address, what is my home/office/gym
DOMAIN_PLACES         — near me, nearby, find a, closest, nearest, what's around
DOMAIN_CHITCHAT       — greetings, thanks, jokes, general questions, anything else

RULES:
- "hi","hello","hey","thanks" → DOMAIN_CHITCHAT only
- "take me home","take me to office" → DOMAIN_NAVIGATION
- "near me","nearby","find a cafe" → DOMAIN_PLACES
- Weather ONLY when user explicitly asks about weather/temperature/rain/climate
- Traffic queries with "there","it" → DOMAIN_TRAFFIC_STATUS not DOMAIN_WEATHER"""),
    ("human", "{text}")
])

_llm            = ChatOllama(model=MODEL, temperature=0.0, num_predict=20, keep_alive=-1)
_structured_llm = _llm.with_structured_output(Domain)
_chain          = _prompt | _structured_llm

_VALID = {"DOMAIN_WEATHER", "DOMAIN_NAVIGATION", "DOMAIN_TRAFFIC_STATUS",
          "DOMAIN_MEMORY", "DOMAIN_PLACES", "DOMAIN_CHITCHAT"}

# ── 1. Chitchat guard ─────────────────────────────────────────────────────────
_CHITCHAT_EXACT = {
    "hi","hii","hiii","hey","hello","howdy","yo","ok","okay","sure","alright",
    "bye","goodbye","thanks","thank you","thx","ty",
    "good morning","good afternoon","good evening","good night",
    "how are you","what's up","sup",
}
_CHITCHAT_RE = [
    r"^(hi+|hey+|hello+)[\s!?.]*$",
    r"\bhow\s+are\s+(you|u)\b",
    r"\bwhat\s+can\s+you\s+do\b",
    r"\bwho\s+are\s+you\b",
    r"\btell\s+me\s+a\s+joke\b",
    r"\bgood\s+(morning|afternoon|evening|night)\b",
]

# ── 2. Keyword map — ORDER MATTERS ────────────────────────────────────────────
_KEYWORD_MAP = [
    # Memory — before navigation
    (["save my","remember my","forget my","delete my","update my",
      "what is my","where is my","tell me my","my home is","my office is",
      "my gym is","my college is"],                                   "DOMAIN_MEMORY"),

    # Places
    (["near me","nearby","nearest","closest","find a ","find the nearest",
      "what's around","around me","close to me"],                     "DOMAIN_PLACES"),

    # Navigation
    (["navigate to","navigate me","take me to","take me there",
      "take me home","take me to office","take me to gym","take me to college",
      "take me to work","route to","direction to","directions to",
      "show me the way","how do i get to","how do i reach",
      "find alternate route","alternate route","go to","fastest route to",
      "check traffic and navigate"],                                   "DOMAIN_NAVIGATION"),

    # Traffic — FIX: added "is it raining there" guard below, NOT here
    # "how is traffic there/right now" → TRAFFIC not WEATHER
    (["how long","how far","eta ","estimated time","time to reach",
      "when will i reach","distance to","traffic to","traffic on",
      "traffic near","traffic in","traffic from","congestion","delay",
      "how much time","how is traffic","check traffic",
      "is it jammed","is it clear","how bad is","road clear",
      "how is the road","how is it there","traffic there"],           "DOMAIN_TRAFFIC_STATUS"),

    # Weather — explicit weather words only
    (["weather","temperature","is it raining","will it rain",
      "raining outside","drizzle","hot outside","cold outside",
      "forecast","sunny outside","humidity","wind speed",
      "is it cloudy","is it clear outside","carry umbrella","need umbrella",
      "what's the weather","how is the weather","is it raining there",
      "is it hot","is it cold"],                                      "DOMAIN_WEATHER"),
]

# FIX: These are traffic followups that look like weather — force TRAFFIC
_TRAFFIC_FOLLOWUP_RE = [
    r"\btraffic\s+(there|here|now|right now|currently)\b",
    r"\bhow\s+is\s+it\s+there\b",
    r"\bis\s+it\s+(jammed|clear|blocked|congested)\b",
    r"\bhow\s+bad\s+is\s+it\b",
    r"\bwill\s+it\s+take\b",
    r"\bhow\s+long\s+will\s+it\s+take\b",
]


def _is_chitchat(text: str) -> bool:
    t = text.lower().strip().rstrip("!?.")
    if t in _CHITCHAT_EXACT:
        return True
    return any(re.search(p, t) for p in _CHITCHAT_RE)


def _keyword_classify(text: str) -> str | None:
    t = text.lower()
    # Check traffic followup patterns first before keyword map
    for pattern in _TRAFFIC_FOLLOWUP_RE:
        if re.search(pattern, t):
            return "DOMAIN_TRAFFIC_STATUS"
    for keywords, domain in _KEYWORD_MAP:
        if any(kw in t for kw in keywords):
            return domain
    return None


def parse_domain(text: str) -> dict:
    if not text or not text.strip():
        return {"domain": "DOMAIN_CHITCHAT"}
    if _is_chitchat(text):
        return {"domain": "DOMAIN_CHITCHAT"}
    kw = _keyword_classify(text)
    if kw:
        return {"domain": kw}
    try:
        result = cast(Domain, _chain.invoke({"text": text}))
        if result and result.domain in _VALID:
            return {"domain": result.domain}
    except Exception:
        pass
    return {"domain": "DOMAIN_CHITCHAT"}