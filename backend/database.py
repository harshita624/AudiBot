"""
database.py — MongoDB connection and collections
"""
from motor.motor_asyncio import AsyncIOMotorClient
from config import MONGO_URL

_client = AsyncIOMotorClient(MONGO_URL)
_db = _client["audibot"]

users_collection    = _db["users"]
chats_collection    = _db["chats"]
sessions_collection = _db["sessions"]

async def init_indexes():
    await users_collection.create_index("email", unique=True)
    await chats_collection.create_index([("user_id", 1), ("session_id", 1)])
    await chats_collection.create_index("timestamp")