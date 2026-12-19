"""Offline desktop shell checks. No real inference, audio playback or screen reading."""
from contextlib import nullcontext
import json
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from types import SimpleNamespace

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"src"))
import xq_shell as ui
import xq_live as live
from xq_dialog import Dialog, request
from xq_voice import Voice


class Fake:
    def __init__(self):
        self.config=dict(voice_text=True)
        self.session=self
        self.stop=threading.Event()
        self.closed=False
        self.wait=False
        self.done="stop"

    def exclusive(self):
        return nullcontext()

    def native(self,body,*,tick):
        assert tick is False
        self.last=body
        if self.wait:
            self.stop.wait(3)
        return dict(status="ok",reply="我在。",voice_locale="zh-TW",tts_text="我在。",finish_reason=self.done)

    def close(self):
        self.closed=True


def pump(root,condition):
    end=time.monotonic()+3
    while not condition() and time.monotonic()<end:
        root.update()
        time.sleep(.01)
    assert condition()


class ChatTests(unittest.TestCase):
    def setUp(self):
        self.app=Fake()
        self.chat=Dialog(lambda:self.app)

    def tearDown(self):
        self.chat.close()

    def test_laziness_and_short_history(self):
        self.assertIsNone(self.chat.app)
        for i in range(5):
            self.assertTrue(self.chat.send(str(i),True))
            self.chat.worker.join(1)
            self.assertFalse(self.chat.send("twice",True))
            self.assertEqual(self.chat.receive(),("ok","我在。","我在。","zh-TW"))
        self.assertEqual(self.chat.history[0]["content"],"2")
        self.assertEqual(len(self.app.last["history"]),6)
        self.assertFalse(self.chat.send("x"*1001,False))

    def test_partial_and_config_muting(self):
        self.app.config["voice_text"]=False
        self.assertIsNone(request(self.app,"a",[],True)[2])
        self.assertFalse(self.app.last["speak"])
        self.app.config["voice_text"]=True
        self.app.done="length"
        self.assertIsNone(request(self.app,"a",[],True)[2])

    def test_close_while_waiting(self):
        self.app.wait=True
        self.chat.send("a",True)
        self.chat.close()
        self.assertFalse(self.chat.worker.is_alive())
        self.assertTrue(self.app.closed)
        self.assertIsNone(self.chat.receive())

    def test_errors_do_not_echo_input(self):
        class Busy(Exception): pass
        with patch.object(self.app,"native",side_effect=Busy("private")):
            self.chat.send("input",False)
            self.chat.worker.join(1)
            result=self.chat.receive()
            self.assertEqual(result[0],"busy")
            self.assertNotIn("private",str(result))
            self.assertEqual(self.chat.history,[])

    def test_real_api_fake_session(self):
        from xiaoqian_pet_api import PetAPI
        cfg=json.loads((ROOT/"config/xiaoqian.example.json").read_text("utf8"))
        self.app.chat=lambda data:dict(choices=[dict(finish_reason="stop",
                              message=dict(content="到。"))],route="local",usage={},timings={})
        api=PetAPI(self.app,cfg)
        with patch.object(api,"companion_ready",return_value=1):
            self.assertEqual(request(api,"在嗎",[],True),("ok","到。","到。","zh-TW"))
            self.assertIsNone(request(api,"在嗎",[],False)[2])

    def test_voice_cancel(self):
        seen=threading.Event()
        def provider(text,locale,cancel,mouth,**options):
            mouth(.8)
            seen.set()
            cancel.wait(2)
            mouth(1)
        voice=Voice(provider,prefs=None)
        self.assertFalse(voice.play("","zh-TW"))
        voice.play("問候","zh-TW")
        self.assertTrue(seen.wait(1))
        self.assertEqual(voice.level,80)
        voice.close()
        self.assertFalse(voice.worker.is_alive())
        self.assertEqual(voice.level,0)

    def test_sapi_flags_and_purge_no_audio(self):
        from xq_voice import sapi
        flag=threading.Event()
        calls=[]
        class MockVoice:
            def Speak(self,text,flags):
                calls.append((text,flags))
                flag.set()
            def WaitUntilDone(self,ms):return False
        with patch("win32com.client.Dispatch",return_value=MockVoice()):
            sapi("<tag>只讀文字</tag>","zh-TW",flag,lambda v:None)
        self.assertEqual(calls,[("<tag>只讀文字</tag>",17),("",19)])


class AssetTests(unittest.TestCase):
    def setUp(self):
        from PIL import Image
        self.t=tempfile.TemporaryDirectory()
        self.base=Path(self.t.name).resolve()
        folder=self.base/"girl"
        folder.mkdir()
        self.file=folder/"demo.model3.json"
        (folder/"demo.moc3").write_bytes(b"MOC3synthetic validation header only")
        Image.new("RGBA",(10,10),(58,220,199,255)).save(folder/"preview.png")
        self.refs={"Moc":"demo.moc3","Textures":["preview.png"]}

    def tearDown(self):
        self.t.cleanup()

    def validate(self):
        self.file.write_text(json.dumps(dict(Version=3,FileReferences=self.refs)),encoding="utf8")
        return live.model_path("girl",self.base)

    def test_header_and_duplicate(self):
        self.assertEqual(self.validate(),self.file)
        (self.file.parent/"other.model3.json").write_text("{}",encoding="utf8")
        with self.assertRaises(ValueError):self.validate()

    def test_reject_paths(self):
        for name in ("../out.png","file:evil.png","https://x.com/x.png","/share.png",r"..\other.png","NUL.png"):
            self.refs["Textures"]=[name]
            with self.assertRaises(ValueError):self.validate()

    def test_missing_motion(self):
        self.refs["Motions"]={"Idle":[{"File":"missing.json"}]}
        with self.assertRaises(ValueError):self.validate()

    def test_static_and_chat(self):
        app=Fake()
        spoken=[]
        root=ui.tk.Tk()
        with patch.object(live,"slot_dir",return_value=self.file.parent):
            p=ui.Shell(root,Dialog(lambda:app),Voice(lambda t,*args,**kw:spoken.append(t),prefs=None),hidden=True)
            try:
                self.assertIsNotNone(p.photo)
                self.assertIsNone(p.live)
                p.toggle()
                p.entry.insert(0,"在嗎")
                p.toggle_voice()
                p.send()
                pump(root,lambda:not p.dialog.pending and bool(spoken))
                self.assertIn("我在。",p.text.get("1.0","end"))
                self.assertEqual(spoken,["我在。"])
                p.slot.set("chibi")
                p.refresh(True)
                self.assertEqual(len(p.dialog.history),2)
                self.assertIsNone(p.photo)
                p.clear()
                self.assertFalse(p.dialog.history)
                with patch.object(live,"Live",side_effect=ValueError()):
                    p.animate()
                    self.assertIsNone(p.live)
                p.move(-200,-200,(0,0,1920,1080))
                self.assertEqual((p.x,p.y),(0,0))
                p.toggle()
                p.close()
            finally:
                p.close()
                p.voice.close()
                p.dialog.close()
                root.destroy()

    def test_voice_settings_and_preview(self):
        root=ui.tk.Tk()
        store=self.base/"audio.json"
        calls=[]
        def speak(text,locale,cancel,mouth,*,voice_id,volume):
            calls.append((voice_id,volume()))
        def catalog():
            return [("v1","聲音一"),("v2","Voice 2")]
        voice=Voice(speak,catalog=catalog,prefs=store)
        with patch.object(live,"slot_dir",side_effect=ValueError()):
            p=ui.Shell(root,Dialog(Fake),voice,hidden=True)
            try:
                p.open_sound()
                pump(root,lambda:p.choices is not None)
                self.assertEqual(p.picker.current(),0)
                p.picker.current(2)
                p.pick_voice()
                p.set_volume("32")
                p.preview()
                pump(root,lambda:bool(calls))
                self.assertEqual(calls,[("v2",32)])
                self.assertIsNone(p.dialog.app)
                self.assertFalse(p.speech.get())
                p.hide_sound()
                self.assertEqual(json.loads(store.read_text()),dict(voice="v2",volume=32))
                new=Voice(speak,prefs=store)
                self.assertEqual((new.volume,new.voice_id),(32,"v2"))
                new.volume=0
                self.assertFalse(new.play("不播放","zh-TW"))
            finally:
                p.close()
                voice.close()
                p.dialog.close()
                root.destroy()

    def test_cancel_during_generation(self):
        app=Fake()
        app.wait=True
        root=ui.tk.Tk()
        spoken=[]
        with patch.object(live,"slot_dir",side_effect=ValueError()):
            p=ui.Shell(root,Dialog(lambda:app),Voice(lambda t,*args,**kw:spoken.append(t),prefs=None),hidden=True)
            try:
                p.toggle_voice()
                p.entry.insert(0,"你好")
                p.send()
                p.toggle_voice()
                p.toggle_voice()
                app.stop.set()
                pump(root,lambda:not p.dialog.pending)
                self.assertEqual(spoken,[])
            finally:
                p.close()
                p.voice.close()
                p.dialog.close()
                root.destroy()

    def test_volume_zero_stops_and_stays_silent_for_pending_reply(self):
        app=Fake()
        app.wait=True
        root=ui.tk.Tk()
        spoken=[]
        started=threading.Event()
        def provider(text,locale,cancel,mouth,*,voice_id,volume):
            spoken.append(text)
            started.set()
            cancel.wait(2)
        p=ui.Shell(root,Dialog(lambda:app),Voice(provider,catalog=lambda:[],prefs=None),hidden=True)
        try:
            p.open_sound()
            pump(root,lambda:p.choices is not None)
            p.preview()
            self.assertTrue(started.wait(1))
            p.set_volume("0")
            self.assertTrue(p.voice.cancel.is_set())
            p.toggle_voice()
            p.hide_sound()
            p.entry.insert(0,"你好")
            p.send()
            p.open_sound()
            p.set_volume("70")
            app.stop.set()
            pump(root,lambda:not p.dialog.pending)
            self.assertFalse(app.last["speak"])
            self.assertEqual(len(spoken),1)
        finally:
            p.close()
            p.voice.close()
            p.dialog.close()
            root.destroy()


if __name__=="__main__":
    unittest.main(verbosity=2)
