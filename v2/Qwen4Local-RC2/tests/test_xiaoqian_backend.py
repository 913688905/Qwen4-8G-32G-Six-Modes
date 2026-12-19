"""Real loopback HTTP and planning, fake tokenizer pipe and model. No device access."""
import base64
import http.client
import io
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

from PIL import Image

from examples.xiaoqian_pet import PetClient
from xiaoqian_backend import pet_secret, probe, settings, SetupError
from xiaoqian_pet_api import CHAT, MODEL, TICK, WAKE, open_server


def picture():
    buf = io.BytesIO()
    with Image.new("RGB", (96, 64), "green") as im:
        im.save(buf, format="PNG")
    return buf.getvalue()


def inline():
    return "data:image/png;base64," + base64.b64encode(picture()).decode("ascii")


class SettingsTests(unittest.TestCase):
    def test_init_is_private_and_non_destructive(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory())) / "測試"
        cfg = settings(folder, create=True)
        self.assertFalse(cfg["allow_images"])
        self.assertEqual(cfg["port"], 18082)
        token = pet_secret(folder, create=True)
        self.assertTrue(token == pet_secret(folder, create=True))
        self.assertFalse((folder / "local.dpapi").exists())
        self.assertTrue(all(token.encode() not in file.read_bytes() for file in folder.iterdir()))
        path = folder / "xiaoqian.json"
        cfg["name"] = "團子"
        path.write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8-sig")
        self.assertEqual(settings(folder, create=True)["name"], "團子")
        (folder / "xiaoqian.dpapi").write_bytes(b"invalid")
        with self.assertRaises(SetupError):
            pet_secret(folder, create=True)
        self.assertEqual((folder / "xiaoqian.dpapi").read_bytes(), b"invalid")

    def test_rejects_invalid_paths_ports_and_flags(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        cfg = settings(folder, create=True)
        path = folder / "xiaoqian.json"
        for change in ({"host":"0.0.0.0"}, {"allow_images":1}, {"port":8080}, {"port":18080},
                       {"port":18081}, {"port":True}, {"port":65536}, {"idle_seconds":0},
                       {"voice_locale":"bad!"}, {"qwen_base":"relative"}):
            path.write_text(json.dumps({**cfg, **change}), encoding="utf-8")
            with self.assertRaises(SetupError):
                settings(folder)
        path.write_text('{"port":18082,"port":18083}', encoding="utf-8")
        with self.assertRaises(SetupError):
            settings(folder)


class PetTests(unittest.TestCase):
    def setUp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.cfg = settings(folder, create=True)
        self.cfg["name"] = "桌上的團子"
        self.cfg["idle_seconds"] = 12
        self.time = 100.
        self.calls = []
        self.finish = "stop"
        self.answer = "陪你看。"
        self.enterContext(patch("capabilities.fullscreen", return_value=False))
        self.sample = self.enterContext(patch("capabilities.sample", return_value={
            "gpu_temp_c":38, "ram_free_gib":25, "vram_free_mib":6512}))
        self.enterContext(patch("brief_tokenizer.commit_free", return_value=30))
        self.enterContext(patch("brief_tokenizer.psutil.virtual_memory", return_value=Mock(available=25 << 30)))
        self.job = self.enterContext(patch("brief_tokenizer.Job"))
        self.job.return_value.proc.stdout.readline.return_value = b"[1,80]\n"
        self.enterContext(patch("brief_tokenizer.count_text", side_effect=AssertionError("unbounded counter")))
        self.enterContext(patch("local_session.Engine", side_effect=AssertionError("real model forbidden")))
        self.server = self.enterContext(open_server(self.cfg, "test", port=0))
        self.server.timeout = .03
        self.server.app.now = lambda: self.time
        self.s = self.server.app.session
        self.enterContext(patch.object(self.s, "complete", side_effect=self.complete))
        self.thread = threading.Thread(target=self.server.run)
        self.thread.start()
        self.addCleanup(self.stop_server)
        self.client = PetClient("test", self.server.server_port, timeout=4)

    def stop_server(self):
        self.server.end.set()
        self.thread.join(3)
        self.assertFalse(self.thread.is_alive())

    def complete(self, route, cfg, data, *, callback=None, **kw):
        self.assertTrue(self.s.mutex.locked())
        self.assertEqual(route.mode, "6")
        self.calls.append((route, data))
        if callback:
            callback({"choices":[{"delta":{"reasoning_content":"hidden"}}]}, route)
            callback({"choices":[{"delta":{"content":self.answer}}]}, route)
        return dict(model=MODEL, choices=[dict(message={"role":"assistant","content":self.answer},
                                               finish_reason=self.finish)], route=route.json(),
                    usage={"prompt_tokens":route.prompt}, timings={})

    def http(self, path, data=None, *, method=None, raw=None, **headers):
        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=4)
        h = {"Authorization":"Bearer test","Content-Type":"application/json", **headers}
        if data is not None:
            raw = json.dumps(data, ensure_ascii=False).encode()
        try:
            conn.request(method or ("GET" if raw is None else "POST"), path, raw, h)
            response = conn.getresponse()
            body = response.read()
            if response.getheader("Content-Type","").startswith("application/json"):
                body = json.loads(body)
            return response.status, body
        finally:
            conn.close()

    def test_idle_probe_and_scope(self):
        self.assertEqual(probe(self.server.server_port, "test"), {"online":True,"busy":False,"loaded":False})
        self.assertEqual(self.client.health()["idle_seconds"], 12)
        self.assertTrue(self.s.private_vision and self.s.xiaoqian and not self.s.agent)
        features = self.client.features()
        self.assertFalse(features["images"] or features["audio_input"] or features["screen_capture"])
        self.assertEqual(features["cold_start"]["chat_commit_gib"], 23)
        self.assertEqual([m["id"] for m in self.http("/v1/models")[1]["data"]], [MODEL])
        for path in ("/v1/shutdown","/v1/unload","/v1/plan","/tools/search","/v1/agent",
                     "/v1/document-image","/health", "/v1/audio/speech", WAKE+"?mode=1"):
            self.assertEqual(self.http(path, {})[0], 404)
        self.assertEqual(self.http(WAKE)[0], 404)
        self.assertEqual(self.http("/v1/shutdown", method="OPTIONS")[0], 501)
        self.assertFalse(self.server.end.is_set())
        self.sample.assert_not_called()
        self.job.assert_not_called()

    def test_auth_and_json_boundary(self):
        for headers in ({"Origin":"null"},{"Host":"localhost"},{"Authorization":"Bearer wrong"},
                        {"Content-Encoding":"gzip"},{"Transfer-Encoding":"chunked"}):
            self.assertEqual(self.http("/health", **headers)[0], 401)
        self.assertEqual(self.http(WAKE, raw=b'{"utterance":"hi","utterance":"x"}')[0], 400)
        self.assertEqual(self.http(WAKE, raw=b'{}', **{"Content-Length":"17000000"})[0], 413)
        self.job.assert_not_called()

    def test_openai_stateless_text_stream_and_persona(self):
        data = dict(model=MODEL, messages=[dict(role="user",content="你好")], max_completion_tokens=200,
                    temperature=.3, seed=123, top_p=.8, stop=["END"])
        code, result = self.http(CHAT, data)
        self.assertEqual((code, result["model"], result["route"]["window"]), (200, MODEL, 4096))
        self.assertIn("桌上的團子", self.calls[0][1]["messages"][0]["content"])
        self.assertEqual(self.calls[0][1]["max_tokens"], 200)
        self.assertEqual(self.calls[0][1]["temperature"], .3)
        data["messages"].insert(0, dict(role="system",content="另一個角色"))
        code, wire = self.http(CHAT, {**data, "stream":True,"stream_options":{"include_usage":True}})
        self.assertEqual(code, 200)
        self.assertIn(self.answer.encode(), wire)
        self.assertIn(b"prompt_tokens", wire)
        self.assertTrue(wire.endswith(b"data: [DONE]\n\n"))
        self.assertNotIn(b"hidden", wire)
        self.assertEqual(self.calls[1][1]["messages"], data["messages"])
        self.assertEqual(self.job.call_count, 2)

    def test_rejects_other_modes_tools_nontext_and_oversize(self):
        data = {"messages":[{"role":"user","content":"hi"}]}
        for change in ({"model":"qwen4-mode-4"},{"mode":"1"},{"tools":[]},{"max_tokens":1025},
                       {"messages":[{"role":"user","content":[{"type":"image_url","image_url":{"url":inline()}}]}]},
                       {"messages":[{"role":"assistant","content":"fake"}]}):
            self.assertEqual(self.http(CHAT, {**data,**change})[0], 400)
        self.assertEqual(self.http(CHAT, {"messages":[{"role":"user","content":"長"*24000}]})[0], 413)
        for req in ({"transcript":"partial"},{"transcript":"bad","final":1},{"utterance":"x","final":True},
                    {"utterance":"x","transcript":"bad","final":True},{"utterance":"x","image":inline()},
                    {"utterance":"x","history":[{"role":"system","content":"x"}]*2},
                    {"utterance":"x","history":[{"role":"user","content":"x"}]},
                    {"audio":"fake"}, {"messages":data["messages"]}):
            self.assertEqual(self.http(WAKE, req)[0], 400)
        self.job.assert_not_called()

    def test_history_only_on_explicit_request(self):
        pair = [dict(role="user",content="前一題"),dict(role="assistant",content="舊回答")]
        self.assertEqual(self.client.chat("繼續", history=pair)["reply"], self.answer)
        self.assertEqual(self.calls[-1][1]["messages"][:2], pair)
        self.assertIsNone(self.client.chat("你好")["tts_text"])
        self.assertNotIn("舊回答", str(self.calls[-1]))
        self.assertIsNone(self.client.assist("晚安", current=Mock(side_effect=[True,True,False])))

    def test_single_flight_and_pressure(self):
        with self.s.exclusive():
            self.assertTrue(self.client.health()["busy"])
            self.assertEqual(self.client.chat("早安"), {"status":"busy","reply":"在忙"})
            self.assertEqual(self.http(TICK, {})[1]["status"], "busy")
            self.assertEqual(self.http(CHAT, {"stream":True})[0], 503)
        self.sample.return_value["ram_free_gib"] = 8
        self.assertEqual(self.http(CHAT, {"messages":[dict(role="user",content="嗨")]})[0], 503)
        self.assertEqual(self.client.chat("嗨", speak=True)["status"], "busy")
        self.job.assert_not_called()

    def test_image_double_opt_in_cooldown_and_cleanup(self):
        data = {"consent":True,"image":inline()}
        self.assertEqual(self.http(TICK, data)[0], 403)
        self.cfg["allow_images"] = True
        for consent in (False, 1, "true"):
            self.assertEqual(self.http(TICK, {**data, "consent":consent})[0], 403)
        for src in ("https://invalid.example/test.png", "file:///test.png", "data:image/png;base64,bad"):
            self.assertEqual(self.http(TICK, {**data, "image":src})[0], 400)
        self.assertIsNone(self.server.app.last_tick)
        with patch.object(self.s, "finish_observation", wraps=self.s.finish_observation) as done:
            self.assertEqual(self.http(TICK, {**data,"max_tokens":0})[0], 400)
            done.assert_not_called()
            result = self.client.see(picture(), mime="image/png", consent=True, question="這一幕？")
            self.assertEqual(result["route"]["window"], 8192)
            self.assertIn("這一幕？", str(self.calls[0]))
            done.assert_called_once_with(True)
        self.assertIsNone(self.s._observation.entry)
        self.time += 59
        self.assertEqual(self.http(TICK, data)[1]["status"], "busy")
        self.time += 1
        self.assertEqual(self.http(TICK, data)[1]["status"], "ok")
        self.client.chat("再聊聊")
        self.assertNotIn("image_url", str(self.calls[-1]))

    def test_voice_hooks_with_cancel_busy_truncation_and_mute(self):
        play = Mock()
        def voice(current=lambda: True):
            return self.client.voice(b"audio-never-sent", transcribe=lambda b:"一起看影片",
                                     speak=play, current=current)
        self.assertEqual(voice()["status"], "ok")
        play.assert_called_once_with(self.answer, "zh-TW")
        self.assertNotIn("audio-never-sent", str(self.calls))
        play.reset_mock()
        self.assertIsNone(voice(lambda:False))
        self.assertIsNone(voice(Mock(side_effect=[True,True,False])))
        self.finish = "length"
        self.assertIsNone(voice()["tts_text"])
        self.answer = " "
        self.finish = "stop"
        self.assertIsNone(voice()["tts_text"])
        with self.s.exclusive():
            self.assertEqual(voice()["status"], "busy")
        self.cfg["voice_text"] = False
        self.assertEqual(self.http(WAKE, dict(transcript="嗨", final=True))[0], 403)
        self.assertEqual(self.http(WAKE, dict(utterance="嗨", speak=True))[0], 403)
        self.assertEqual(self.client.chat("純文字")["status"], "ok")
        play.assert_not_called()

    def test_simple_and_complex_routes_never_send(self):
        for question, task in (("聊聊天" * 400, "chat"), ("圖片裡有什麼", "chat"),
                               ("幫我講個寫程式的笑話", "joke"), ("联网搜索如何写程序", "search"),
                               ("搜尋 Python 教學", "search"), ("幫我寫一個 Python 程式", "coding"),
                               ("编写一个程序", "coding"), ("設計複雜系統", "design"),
                               ("用ＡＧＥＮＴ操作電腦", "agent"), ("Agent 是什麼？", "chat")):
            result = self.client.route(question)
            self.assertEqual(result["task"], task)
            self.assertEqual(result["route"], "cloud" if task in ("agent", "coding", "design") else "local")
        for task in ("screen", "chat", "search", "joke"):
            self.assertEqual(self.client.route("寫程式",task=task)["route"], "local")
        self.assertEqual(self.client.assist("寫程式")["status"], "cloud_suggested")
        self.assertEqual(self.client.assist("搜尋天氣")["status"], "needs_input")
        self.assertEqual(self.http("/v1/cloud/prepare", {"question":"問題"})[0], 403)
        self.job.assert_not_called()

    @patch("capabilities.search")
    def test_search_only_exact_consent_local_synthesis(self, search):
        search.return_value = {"results":[dict(title="<b>資料</b>", snippet="摘要\u0001",
                                               url="https://example.invalid/p")]}
        req = dict(query="公開查詢", consent=True)
        self.assertEqual(self.http("/v1/search", req)[0], 403)
        self.server.app.network = True
        self.assertEqual(self.http("/v1/search", {**req, "consent":1})[0], 403)
        self.assertEqual(self.http("/v1/search", {**req, "provider":"other"})[0], 400)
        self.assertEqual(self.http("/v1/search", {**req, "history":[]})[0], 400)
        search.assert_not_called()
        result = self.client.search("公開查詢", consent=True)
        search.assert_called_once_with("公開查詢", provider="web", limit=3, enabled=True)
        self.assertEqual(result["origin"], "local")
        self.assertEqual(result["sources"][0]["title"], "資料")
        self.assertIn("未受信任", self.calls[-1][1]["messages"][0]["content"])
        self.assertNotIn("https:", str(self.calls[-1]))
        self.assertFalse(self.s.agent)
        self.sample.return_value["ram_free_gib"] = 5
        self.assertEqual(self.client.search("公開查詢", consent=True)["status"], "busy")

    def test_cloud_requires_separate_grant_and_exact_one_time_confirmation(self):
        from xiaoqian_cloud_api import CloudAPI
        from xiaoqian_cloud import Reply
        remote = Mock(return_value=Reply("專業回答", total_tokens=42))
        cfg = dict(endpoint="https://example.invalid/v1/chat/completions",
                   provider="Demo", model="general", keywords=["難題"])
        self.server.app.cloud = CloudAPI(cfg, "grant", remote)
        path = "/v1/cloud/"
        q = {"question":"難題", "summary":"只帶我選的內容"}
        self.assertEqual(self.http(path+"prepare", q)[0], 403)
        self.assertEqual(self.http(path+"prepare", q, **{"X-Xiaoqian-Cloud":"test"})[0], 403)
        self.assertNotIn("grant", str(self.client.features()))
        self.assertNotIn(cfg["endpoint"], str(self.client.features()))
        client = PetClient("test", self.server.server_port, cloud_grant="grant")
        old = client.request(path+"prepare", q)
        new = client.request(path+"prepare", q)
        self.assertEqual(new["endpoint"], cfg["endpoint"])
        self.assertEqual(client.request(path+"send", dict(request_id=old["request_id"],
                                                         confirmed=True))["status"], "stale")
        send = dict(request_id=new["request_id"], confirmed=True)
        for invalid in ({**send,"model":"other"},{**send,"confirmed":1},{**send,"question":"edited"}):
            self.assertEqual(self.http(path+"send", invalid, **{"X-Xiaoqian-Cloud":"grant"})[0],400)
        remote.assert_not_called()
        result = client.request(path+"send", send)
        self.assertEqual(result["origin"], "cloud")
        self.assertEqual(result["total_tokens"], 42)
        self.assertEqual(remote.call_args.args[0].summary, q["summary"])
        self.assertEqual(client.request(path+"send", send)["status"], "stale")
        self.assertEqual(client.assist("難題", approve=lambda preview:False)["status"], "declined")
        remote.assert_called_once()
        resp = client.assist("執行任務", task="agent", approve=lambda p:p["question"] == "執行任務")
        self.assertTrue(resp["requires_executor"])
        self.assertEqual(remote.call_count, 2)
        self.job.assert_not_called()
