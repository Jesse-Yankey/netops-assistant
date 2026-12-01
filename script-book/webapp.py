"""
webapp.py
A local web GUI for the Ollama-backed network agent, built for demoing the
project (e.g. to a boss/stakeholder) rather than living in a terminal.

Run:
    pip install flask --break-system-packages
    export OLLAMA_MODEL=qwen2.5:14b        # optional, defaults set in ollama_agent.py
    export OLLAMA_HOST=http://192.168.1.50:11434   # optional, only if not localhost
    python3 webapp.py

Then open http://localhost:5050 in a browser. Single user, single process --
this is a demo/ops tool, not a multi-tenant app, so conversation history and
device state are kept in memory rather than behind auth/sessions.
"""

import os

from flask import Flask, jsonify, render_template, request

#import ollama

import config
#import ollama_agent
import tools

app = Flask(__name__)

# In-memory conversation history for the (single) demo session.
#_history = [{"role": "system", "content": ollama_agent.SYSTEM_PROMPT}]


@app.route("/")
def index():
    return render_template("index.html")


#@app.route("/api/status")
#def status():
#    """Connectivity check: is Ollama reachable, and what's in the inventory (no live poll)."""
#    host_label = ollama_agent.OLLAMA_HOST or "localhost:11434"
#    ollama_ok = True
#    ollama_error = None
#    try:
#        client = ollama.Client(host=ollama_agent.OLLAMA_HOST) if ollama_agent.OLLAMA_HOST else ollama.Client()
#        client.list()
#    except Exception as e:
#        ollama_ok = False
#        ollama_error = str(e)

#    devices = config.load_devices()
#    return jsonify({
#        "ollama_ok": ollama_ok,
#        "ollama_error": ollama_error,
#        "model": ollama_agent.MODEL,
#        "host": host_label,
#        "device_count": len(devices),
#        "device_names": [d["name"] for d in devices],
#    })


@app.route("/api/devices")
def devices():
    """Live per-device identity + reachability, via SNMP (concurrent, ~TIMEOUT worst case)."""
    results = tools.get_switch_inventory()
    out = []
    for r in results:
        reachable = bool(r.get("sysName"))
        out.append({
            "name": r.get("device"),
            "reachable": reachable,
            "sysName": r.get("sysName"),
            "sysDescr": r.get("sysDescr"),
        })
    return jsonify(out)


@app.route("/api/ask", methods=["POST"])
def ask():
    payload = request.get_json(force=True) or {}
    question = (payload.get("question") or "").strip()
    if not question:
        return jsonify({"error": "Ask something first."}), 400

    try:
        result = ollama_agent.ask(question, history=_history, return_trace=True)
    except Exception as e:
        return jsonify({"error": f"{type(e).__name__}: {e}"}), 502

    return jsonify(result)


@app.route("/api/reset", methods=["POST"])
def reset():
    global _history
    _history = [{"role": "system", "content": ollama_agent.SYSTEM_PROMPT}]
    return jsonify({"ok": True})


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5050))
#    print(f"NetOps Assistant GUI on http://localhost:{port}  (model: {ollama_agent.MODEL})")
    print(f"NetOps Assistant GUI on http://localhost:{port}")
    app.run(host="0.0.0.0", port=port, debug=False)

