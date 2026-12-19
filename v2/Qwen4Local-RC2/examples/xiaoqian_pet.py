"""Copy this standard-library client into a trusted desktop-pet host, not its web view."""
import argparse
import base64
import getpass
import http.client
import json
import os


class PetClient:
    def __init__(self, key, port=18082, *, timeout=180, cloud_grant=None):
        self._key, self.port, self.timeout = key, port, timeout
        self._cloud_grant = cloud_grant

    def request(self, path, data=None):
        # Direct loopback connection. Never send the bearer through a proxy or redirect.
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=self.timeout)
        try:
            payload = None if data is None else json.dumps(data, ensure_ascii=False).encode("utf-8")
            headers = {"Authorization": "Bearer " + self._key, "Content-Type": "application/json"}
            if self._cloud_grant and path in ("/v1/cloud/prepare", "/v1/cloud/send", "/v1/cloud/cancel"):
                headers["X-Xiaoqian-Cloud"] = self._cloud_grant
            conn.request("GET" if data is None else "POST", path, body=payload, headers=headers)
            response = conn.getresponse()
            raw = response.read(2 * 1024 * 1024)
            if response.status != 200:
                raise RuntimeError(f"Xiaoqian HTTP {response.status}")
            return json.loads(raw)
        finally:
            conn.close()

    def health(self):
        return self.request("/health")

    def features(self):
        return self.request("/v1/capabilities")

    def chat(self, text, *, history=(), speak=False):
        return self.request("/v1/wake", dict(utterance=text, history=list(history), speak=speak))

    def route(self, question, *, task="auto"):
        return self.request("/v1/route", dict(question=question, task=task))

    def search(self, query, *, consent, provider="web"):
        if consent is not True:
            raise PermissionError("confirm the exact public query first")
        return self.request("/v1/search", dict(query=query, consent=True, provider=provider))

    def assist(self, question, *, task="auto", approve=None, current=lambda: True):
        """Call only with user-authored text. No automatic search, screen or cloud access.
        approve(preview) must show the whole preview and wait for the user's decision.
        """
        if not current():
            return None
        route = self.route(question, task=task)
        if not current():
            return None
        if route["task"] in ("search", "screen"):
            return dict(status="needs_input", **route)
        if route["route"] == "local":
            answer = self.chat(question)
            return answer if current() else None
        if not (route["cloud_configured"] and self._cloud_grant and approve and current()):
            return dict(status="cloud_suggested", **route)
        preview = self.request("/v1/cloud/prepare", dict(question=question))
        if preview.get("status") != "needs_confirmation":
            return preview
        rid = preview["request_id"]
        accepted = False
        try:
            accepted = current() and approve(dict(preview)) is True and current()
        finally:
            if not accepted:
                self.request("/v1/cloud/cancel", dict(request_id=rid))
        if not accepted:
            return {"status":"declined"}
        result = self.request("/v1/cloud/send", dict(request_id=rid, confirmed=True))
        result["requires_executor"] = route["requires_executor"]
        return result if current() else None

    def see(self, image_bytes, *, consent, question="聊聊這一幕。", mime="image/jpeg", speak=False):
        if consent is not True:
            raise PermissionError("confirm the selected window first")
        if mime not in ("image/jpeg", "image/png"):
            raise ValueError("use a JPEG or PNG")
        image = "data:" + mime + ";base64," + base64.b64encode(image_bytes).decode("ascii")
        return self.request("/v1/tick", dict(image=image, consent=True, question=question, speak=speak))

    def voice(self, audio, *, transcribe, speak, current, history=()):
        """Host calls this on its own worker after wake/PTT and end-of-speech.
        transcribe(audio) returns the final string. current() checks the turn
        generation and user consent. speak(text, locale) accepts plain text only.
        """
        if not current():
            return None
        final = transcribe(audio)
        if not isinstance(final, str) or not final.strip() or not current():
            return None
        result = self.request("/v1/wake", dict(transcript=final, final=True,
                                                history=list(history), speak=True))
        if not current():
            return None
        if result.get("status") == "ok" and result.get("finish_reason") == "stop" and result.get("tts_text"):
            speak(result["tts_text"], result["voice_locale"])
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=18082)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--chat", action="store_true", help="send one local message after checking health")
    mode.add_argument("--assist", action="store_true", help="try task routing with explicit confirmation")
    args = parser.parse_args()
    key = os.environ.get("XIAOQIAN_API_KEY") or getpass.getpass("Xiaoqian API key: ")
    client = PetClient(key, args.port)
    print(client.health())
    print(client.features())
    if args.chat:
        print(client.chat(input("Message: "))["reply"])
    if args.assist:
        question = input("Question: ")
        decision = client.route(question)
        print(decision)
        if decision["task"] == "search":
            query = input("Public search query (leave empty to cancel): ")
            if query and input(f"Send {query!r} to Bing? [y/N] ").lower() == "y":
                print(client.search(query, consent=True))
            return
        if decision["route"] == "cloud" and decision["cloud_configured"]:
            grant = getpass.getpass("Xiaoqian cloud grant (not the provider key): ")
            client = PetClient(key, args.port, cloud_grant=grant)
        def approve(preview):
            print(json.dumps(preview, ensure_ascii=False, indent=2))
            return input("Send exactly this text? Charges may apply. [y/N] ").lower() == "y"
        print(client.assist(question, approve=approve))


if __name__ == "__main__":
    main()
