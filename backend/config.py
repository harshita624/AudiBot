MODEL = "tinyllama:latest"
EMBED_MODEL = "nomic-embed-text"
DEFAULT_CITY = "Bhubaneswar"

REFERENCE_WORDS   = {"there", "here", "it", "that place", "same place", "that location"}

# FIX: Expanded to include common label variants users might say.
# memory_handler._extract_label() scans the raw user text word-by-word for these,
# so every label you add here must be a single lowercase word.
EVERYDAYLOCATIONS = {
    "home", "house",
    "office", "work", "workplace",
    "college", "university", "school",
    "gym", "fitness",
    "hospital", "clinic",
    "market", "mall",
    "temple", "church", "mosque",
}

# JWT Auth
SECRET_KEY  = "audibot-secret-key-change-in-production"
ALGORITHM   = "HS256"
ACCESS_TOKEN_EXPIRE_DAYS = 30

MONGO_URL = "mongodb+srv://harshita:kartik4903@cluster0.ffmyti0.mongodb.net/audibot"