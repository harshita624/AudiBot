"""
driver_rag.py — Per-user ChromaDB vector memory
"""
import sys, os
_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import logging
import chromadb
from langchain_ollama import OllamaEmbeddings
from config import EMBED_MODEL
from typing import Optional

logger = logging.getLogger(__name__)

_chroma_client = chromadb.PersistentClient(path="driver_memory")
_embedder      = OllamaEmbeddings(model=EMBED_MODEL)


def _get_embedding(text: str) -> list[float]:
    try:
        emb = _embedder.embed_query(text)
        logger.info(f"Embedding OK for '{text[:40]}'")
        return emb
    except Exception as e:
        logger.error(f"Embedding FAILED for '{text[:40]}': {type(e).__name__}: {e}")
        raise


def _get_collection(user_id: Optional[str] = None):
    name = f"driver_{user_id}" if user_id else "driver_collection"
    name = name.replace("-", "_").replace(".", "_")[:63]
    if name.startswith("_"):
        name = "u" + name
    return _chroma_client.get_or_create_collection(name=name)


def store_memory(user_address: dict, user_id: Optional[str] = None) -> dict:
    if not user_address.get("location"):
        return {"reply": "Say an address to remember", "action": "CLARIFY", "data": {}}

    label       = user_address["label"]
    location    = user_address["location"]
    memory_text = f"{label}: {location}"

    print(f"[RAG] store_memory: user={user_id} label={label!r} location={location!r}")

    try:
        collection = _get_collection(user_id)
        emb = _get_embedding(memory_text)
        collection.upsert(
            ids=[label],
            embeddings=[emb],
            documents=[location],
            metadatas=[{"type": "address", "label": label, "location": location}]
        )
        print(f"[RAG] ✅ stored: {memory_text!r}")
        return {
            "reply":  f"Got it. I'll remember your {label} address.",
            "action": "REPLY",
            "data":   {"stored": memory_text}
        }
    except Exception as e:
        print(f"[RAG] ❌ store_memory FAILED: {type(e).__name__}: {e}")
        logger.error(f"store_memory failed [{user_id}]: {type(e).__name__}: {e}")
        return {"reply": "I couldn't save that to memory.", "action": "ERROR", "data": {"error": str(e)}}


def update_memory(user_address: dict, user_id: Optional[str] = None) -> dict:
    if not user_address.get("location"):
        return {"reply": "Please provide the new address to update.", "action": "CLARIFY", "data": {}}

    label       = user_address["label"]
    location    = user_address["location"]
    memory_text = f"{label}: {location}"

    try:
        collection = _get_collection(user_id)
        existing   = collection.get(ids=[label])
        if not existing["ids"]:
            return {
                "reply":  f"I don't have a {label} address saved yet. Say 'save my {label}' to add one.",
                "action": "CLARIFY",
                "data":   {"missing_label": label}
            }
        emb = _get_embedding(memory_text)
        collection.update(
            ids=[label],
            embeddings=[emb],
            documents=[location],
            metadatas=[{"type": "address", "label": label, "location": location}]
        )
        return {"reply": f"Done, I've updated your {label} address.", "action": "REPLY", "data": {"updated": memory_text}}
    except Exception as e:
        logger.error(f"update_memory failed [{user_id}]: {e}")
        return {"reply": "I couldn't update that in memory.", "action": "ERROR", "data": {}}


def delete_memory(user_text: str, user_id: Optional[str] = None) -> dict | None:
    text_lower = user_text.lower()
    trigger = next((t for t in ("forget", "delete") if text_lower.startswith(t)), None)
    if not trigger:
        return None

    topic = user_text[len(trigger):].strip()
    if not topic:
        return {"reply": "What would you like me to delete?", "action": "CLARIFY", "data": {}}

    try:
        collection = _get_collection(user_id)
        emb        = _get_embedding(topic)
        results    = collection.query(query_embeddings=[emb], n_results=1)
        if not results["ids"] or not results["ids"][0]:
            return {"reply": f"I don't have anything stored about {topic}.", "action": "REPLY", "data": {}}
        collection.delete(ids=[results["ids"][0][0]])
        return {"reply": "Done, I've forgotten that.", "action": "REPLY", "data": {"deleted_topic": topic}}
    except Exception as e:
        logger.error(f"delete_memory failed [{user_id}]: {e}")
        return {"reply": "I couldn't delete that from memory.", "action": "ERROR", "data": {}}


def retrieve_memory(query: str, user_id: Optional[str] = None) -> str:
    """Returns single best match — n_results=1 prevents address mixing."""
    if not query or not query.strip():
        return ""
    try:
        collection = _get_collection(user_id)
        emb        = _get_embedding(query)
        results    = collection.query(query_embeddings=[emb], n_results=1, include=["documents"])
        documents  = results.get("documents") or [[]]
        docs       = documents[0] if documents else []
        return docs[0] if docs else ""
    except Exception as e:
        logger.error(f"retrieve_memory failed [{user_id}]: {e}")
        return ""