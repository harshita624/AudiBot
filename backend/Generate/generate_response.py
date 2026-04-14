# Generate/generate_response.py
from __future__ import annotations
import re
from langchain_ollama import ChatOllama
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser
from config import MODEL

_RULES = [
    (r"^(hi+|hey+|hello+|howdy|yo)[\s!?.]*$",
     "Hey! I'm Hey Shift, your driving assistant. Ask me for directions, traffic, or weather!"),
    (r"\bgood\s+(morning|afternoon|evening|night)\b",
     "Good to hear from you! Ready to help you navigate. Where are you headed?"),
    (r"\bhow\s+are\s+(you|u)\b",
     "Doing great and ready to navigate! What do you need?"),
    (r"\b(thank|thanks|thx|ty)\b",
     "You're welcome! Safe driving!"),
    (r"\b(bye|goodbye|see\s+you|later)\b",
     "Take care and drive safe!"),
    (r"\b(joke|funny)\b",
     "I'm better at finding routes than jokes! Where do you need to go?"),
    (r"\bwhat\s+can\s+you\s+do\b|\bhelp\b",
     "I can give directions, check traffic, tell you the weather, and remember your saved addresses!"),
    (r"\bwho\s+are\s+you\b|\bwhat\s+are\s+you\b",
     "I'm Hey Shift — your driving assistant! I can navigate, check traffic, and tell you the weather."),
    (r"\b(ok|okay|alright|sure|got\s+it)\b",
     "Got it! Let me know if you need anything."),
    (r"\bcolou?rs?\s+(in|of)\s+traffic\s+lights?\b",
     "Traffic lights use Red (stop), Yellow (slow down), and Green (go)!"),
    (r"\bhey\s+shift\b",
     "Hey! I'm Hey Shift, your driving assistant. Ask me for directions, traffic, or weather!"),
]

_prompt = ChatPromptTemplate.from_messages([
    ("system", """You are Hey Shift, a voice assistant for drivers.
Answer in ONE sentence only. Be direct and helpful.
Never roleplay a conversation. Never write 'User:' or 'Assistant:'.
Never say you are an AI."""),
    ("human", "{user_text}")
])

_llm   = ChatOllama(model=MODEL, temperature=0.3, num_predict=60, keep_alive=-1)
_chain = _prompt | _llm | StrOutputParser()


def chat(text: str) -> dict:
    if not text or not text.strip():
        return {"reply": "Could you say that again?", "action": "REPLY"}

    t = text.lower().strip()

    for pattern, response in _RULES:
        if re.search(pattern, t):
            return {"reply": response, "action": "REPLY"}

    try:
        result = _chain.invoke({"user_text": text})
        if result and "User:" not in result and "Assistant:" not in result:
            return {"reply": result.strip(), "action": "REPLY"}
    except Exception:
        pass

    return {"reply": "I'm Hey Shift! Ask me for directions, traffic, or weather.",
            "action": "REPLY"}