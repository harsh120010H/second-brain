import sys, time, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import db, engine, llm, prompt
from app.config import S

S.timeout = 120
c = db.init(":memory:")
say = sys.argv[1] if len(sys.argv) > 1 else "jeans leni hai aur kal Python course dekhna hai"
msgs = [{"role": "system", "content": prompt.build(engine.context(c), db.now())},
        {"role": "user", "content": say}]
print("prompt chars:", len(msgs[0]["content"]))
t = time.time()
try:
    text, m = llm._cloud(msgs)
    print(f"{m}: {time.time()-t:.1f}s, {len(text)} chars\n{text[:600]}")
except Exception as e:
    print(type(e).__name__, e, f"after {time.time()-t:.1f}s")