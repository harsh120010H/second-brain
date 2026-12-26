import os
from dotenv import load_dotenv

load_dotenv()


def _list(name):
    return [x.strip() for x in os.getenv(name, "").split(",") if x.strip()]


class S:
    base_url = os.getenv("LLM_BASE_URL", "https://integrate.api.nvidia.com/v1").rstrip("/")
    keys = _list("LLM_API_KEYS")
    model = os.getenv("LLM_MODEL", "").strip()
    fallback_models = _list("LLM_FALLBACK_MODELS")
    timeout = float(os.getenv("LLM_TIMEOUT", "30"))
    retries = int(os.getenv("LLM_MAX_RETRIES", "1"))
    json_mode = os.getenv("LLM_JSON_MODE", "0") == "1"
    base_url2 = os.getenv("LLM2_BASE_URL", "https://api.groq.com/openai/v1").rstrip("/")
    keys2 = _list("LLM2_API_KEYS")
    model2 = os.getenv("LLM2_MODEL", "").strip()
    fallback_models2 = _list("LLM2_FALLBACK_MODELS")
    timeout2 = float(os.getenv("LLM2_TIMEOUT", "20"))
    stt_base_url = os.getenv("STT_BASE_URL", "https://api.groq.com/openai/v1").rstrip("/")
    stt_keys = _list("STT_API_KEYS")
    stt_model = os.getenv("STT_MODEL", "whisper-large-v3-turbo")
    stt_language = os.getenv("STT_LANGUAGE", "").strip()
    stt_prompt = os.getenv("STT_PROMPT", "jeans leni hai, kal Python course dekhna hai, aaj raat 9pm laundry se kapde laane hai, Goa Trip ki nayi list bana, shopping list dikha")
    app_token = os.getenv("APP_TOKEN", "")
    data_dir = os.getenv("DATA_DIR", "data")
    user_daily_limit = int(os.getenv("USER_DAILY_LIMIT", "60"))
    ollama_url = os.getenv("OLLAMA_URL", "").strip()
    ollama_model = os.getenv("OLLAMA_MODEL", "").strip()
    ollama_think = os.getenv("OLLAMA_THINK", "0") == "1"
    ollama_audit = os.getenv("OLLAMA_AUDIT", "0") == "1"
    conf = float(os.getenv("LLM_CONFIDENCE_THRESHOLD", "0.6"))
    tz = os.getenv("TIMEZONE", "Asia/Kolkata")
    db_path = os.getenv("DB_PATH", "brain.db")
    use_mock = os.getenv("USE_MOCK", "0") == "1"
