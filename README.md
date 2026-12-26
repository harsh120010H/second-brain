# Silent Second Brain - Package A (backend)

## Setup (Windows PowerShell)
    cd second_brain
    python -m venv venv
    venv\Scripts\activate
    pip install -r requirements.txt
    copy .env.example .env      # phir .env mein key aur model bhar

## .env mein minimum
    LLM_BASE_URL=https://integrate.api.nvidia.com/v1
    LLM_API_KEYS=nvapi-...
    LLM_MODEL=<fast non-reasoning model ka naam, nvidia_nim/ prefix ke bina>

## Chalana
    pytest -q                          # logic tests (internet nahi chahiye)
    python eval/run_eval.py            # REAL model pe 13 Hinglish cases
    python -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
    # browser: http://localhost:8000/docs  -> POST /voice {"transcript": "jeans leni hai"}

## Fallback chain
cloud model -> cloud fallback models (har key ke saath) -> Ollama -> raw Inbox (kuch kabhi lose nahi hota)

## Ollama (optional)
OLLAMA_MODEL=<model naam>, OLLAMA_AUDIT=1 -> har command ke baad local model check karta hai ki kuch chhoota to nahi.
OLLAMA_THINK=0 se thinking band karne ki koshish hoti hai (model support kare to).

## Safety nets (model pe bharosa nahi)
- nayi list sirf tab jab transcript mein "nayi list / list bana" jaisa ho
- unknown list id ya confidence < 0.6 -> Inbox (suggestion ke saath)
- model ne kuch chhoda (clauses > actions) -> poora transcript Inbox mein flag
- AI down -> raw transcript Inbox mein, ai_unavailable=true
- har voice command = ek batch, /undo se poora reverse
