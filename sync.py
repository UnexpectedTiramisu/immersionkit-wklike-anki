import requests

from .state import config


def before_sync():
    print("[DEBUG] Before sync hook called")
    if config.get("mode") == "client":
        try:
            print("[DEBUG] Trying to call server")
            response = requests.post(
                f"http://{config.get('server_url')}:{config.get('server_anki_connect_port')}",
                json={
                    "action": "sync",
                    "version": 6,
                },
            )
            print(f"[DEBUG] Server response: {response.text}")
        except Exception as e:
            print(f"[ERROR] Error calling server: {e}")
    else:
        print("[DEBUG] Not in client mode, skipping sync request on other machine")
