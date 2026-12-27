import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"

DATABASE_URL = os.getenv("DATABASE_URL") or f"sqlite:///{ROOT / 'twiggy.db'}"
# Neon and Render give postgres:// urls, SQLAlchemy wants the driver name too
for prefix in ("postgres://", "postgresql://"):
    if DATABASE_URL.startswith(prefix):
        DATABASE_URL = "postgresql+psycopg://" + DATABASE_URL.removeprefix(prefix)

# Any provider with an OpenAI-style API works: Gemini, Groq, OpenRouter
LLM_BASE_URL = os.getenv("LLM_BASE_URL") or "https://generativelanguage.googleapis.com/v1beta/openai/"
LLM_API_KEY = os.getenv("LLM_API_KEY", "").strip()
LLM_MODEL = os.getenv("LLM_MODEL") or "gemini-3.5-flash-lite"
# dollars per million tokens, only used for the cost column in the evals
LLM_PRICE_IN = float(os.getenv("LLM_PRICE_IN") or 0.30)
LLM_PRICE_OUT = float(os.getenv("LLM_PRICE_OUT") or 2.50)

# Genie talks to our own MCP server over HTTP, like any other client would
MCP_URL = os.getenv("MCP_URL") or f"http://127.0.0.1:{os.getenv('PORT', '8000')}/mcp"

# 10 means a 30 minute delivery finishes in 3 real minutes
SIM_SPEED = float(os.getenv("SIM_SPEED") or 10)

CONFIRMATION_MINUTES = 10
SECOND_YES_ABOVE = 2000
MAX_QUANTITY = 20
TOKEN_DAYS = 7
