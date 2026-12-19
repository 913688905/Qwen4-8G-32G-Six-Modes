"""Live2D input and gaze, without touching desktop pixels or moving the cursor."""
from pathlib import Path
import sys
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock,patch
from PIL import Image

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
import xq_live as live
import xq_shell as ui


class Gaze(unittest.TestCase):
    def test_fixed_pointer_only_breathes(self):
        model=Mock()
        model.GetParamIds.return_value=["ParamBreath","ParamAngleX","ParamAngleY","ParamAngleZ"]
        model.GetParamMinById.side_effect=lambda k:0 if k=="ParamBreath" else -30
        model.GetParamMaxById.side_effect=lambda k:1 if k=="ParamBreath" else 30
        model.GetParamDefaultById.return_value=0
        values={}
        model.SetParamById.side_effect=lambda k,v:values.setdefault(k,[]).append(v)
        gaze=live.Gaze(model)
        for _ in range(120):
            gaze.apply(model,(0,0),1/24)
        self.assertEqual(set(values["ParamAngleX"]+values["ParamAngleY"]),{0})
        self.assertNotIn("ParamAngleZ",values)
        self.assertTrue(.05<min(values["ParamBreath"])<.1)
        self.assertTrue(.5<max(values["ParamBreath"])<.55)
        gaze.apply(model,(1,0),1/30)
        self.assertGreater(values["ParamAngleX"][-1],0)

    def test_direction_and_negative_monitor(self):
        for slot in ("girl","chibi"):
            layout=(-480,868,480,640)
            for point,side in [((-1024,700),1),((200,1400),-1)]:
                x,y=live.gaze_target(slot,layout,point)
                self.assertGreater(y*side,0)
                self.assertLess(x*side,0)
                self.assertLess(x*x+y*y,1)
            self.assertEqual(live.gaze_target(slot,layout,None),(0.,0.))

    def test_smoothing_clamp_and_missing_parameters(self):
        m=Mock()
        m.GetParamIds.return_value=["ParamAngleX","ParamEyeBallY","ParamMouthOpenY"]
        m.GetParamMinById.return_value=-2.
        m.GetParamMaxById.return_value=2.
        m.GetParamDefaultById.return_value=0.
        a,b=live.Gaze(m),live.Gaze(m)
        a.apply(m,(1.,-1.),1/6)
        for _ in range(3):
            b.apply(m,(1.,-1.),1/18)
        self.assertAlmostEqual(a.xy[0],b.xy[0])
        m.SetParamById.assert_any_call("ParamAngleX",2.)
        self.assertEqual(m.SetParamById.call_count,8)
        b.apply(m,(0.,0.),2.)
        self.assertLess(abs(b.xy[1]),.001)


class Fan(unittest.TestCase):
    def setUp(self):
        self.model=Mock()
        self.model.GetParamIds.return_value=["ParamArmLSwing","ParamFanFolded","ParamBodyAngleZ"]
        self.model.GetParamDefaultById.return_value=0.
        self.model.GetParamMinById.return_value=-10.
        self.model.GetParamMaxById.return_value=1.
        self.values={}
        self.model.SetParamById.side_effect=self.values.__setitem__
        self.fan=live.IdleFan(self.model,0.,lambda lo,hi:lo)
        for t in range(1,20):
            self.fan.apply(self.model,t,False)
        self.assertEqual(self.values,{})

    def test_one_fan_cycle_natural_return_and_cooldown(self):
        samples=[]
        for i in range(121):
            self.fan.apply(self.model,20+i/30,False)
            samples.append(self.values.copy())
        self.assertEqual(set(self.values),set(self.model.GetParamIds()))
        self.assertTrue(all(not .5<s["ParamFanFolded"]<1. for s in samples))
        self.assertEqual(samples[18]["ParamFanFolded"],1.)
        self.assertAlmostEqual(samples[18]["ParamBodyAngleZ"],-2.5)
        self.assertAlmostEqual(samples[42]["ParamBodyAngleZ"],-1.5)
        self.assertAlmostEqual(samples[42]["ParamArmLSwing"],.26)
        self.assertEqual(set(self.values.values()),{0.})
        self.assertAlmostEqual(self.fan.due,68.6,places=1)

    def test_busy_and_suspend_cancel_or_defer(self):
        self.fan.apply(self.model,20,True)
        self.fan.apply(self.model,200,False)
        self.assertFalse(self.values)
        for t in range(201,206):
            self.fan.apply(self.model,t,False)
        self.assertEqual(self.values["ParamFanFolded"],1)
        self.fan.apply(self.model,205.1,True)
        self.assertEqual(set(self.values.values()),{0.})
        self.assertIsNone(self.fan.started)
        self.fan.apply(self.model,600,False)
        self.assertGreater(self.fan.due,600)

    def test_fan_requires_compatible_rig_not_a_slot_name(self):
        path=Mock()
        path.read_text.return_value='{"FileReferences":{}}'
        self.assertFalse(live.supports_fan(self.model,path))
        path.read_text.return_value='{"FileReferences":{"Motions":{"FanFolded":[{}],"FanOpen":[{}]}}}'
        self.assertTrue(live.supports_fan(self.model,path))
        self.model.GetParamDefaultById.return_value=1.
        self.assertFalse(live.supports_fan(self.model,path))
        self.model.GetParamIds.return_value=[]
        self.assertFalse(live.supports_fan(self.model,path))

    def test_private_buffer_origin_and_failure(self):
        from xq_identity import TEMPLATE_BYTES,Avatar
        from test_xq_identity import fixture
        gl=Mock()
        image=fixture()
        gl.glReadPixels.return_value=image.transpose(Image.Transpose.FLIP_TOP_BOTTOM).tobytes()
        ref=bytearray(1+TEMPLATE_BYTES)
        live.publish_reference(gl,image.size,ref)
        self.assertEqual(ref[0],1)
        self.assertEqual(ref[1:],Avatar.snapshot((0,0,240,320),image).template)
        gl.glReadPixels.side_effect=OSError()
        ref=bytearray(1+TEMPLATE_BYTES)
        live.publish_reference(gl,image.size,ref)
        self.assertEqual(ref[0],0)


class LiveClicks(unittest.TestCase):
    def setUp(self):
        self.root=ui.tk.Tk()
        self.renderer=Mock(state=[0,0,0,0,live.ACTIVE,0,10,0,1])
        self.renderer.update.return_value=live.ACTIVE
        patch.object(ui,"load_picture",return_value=Image.new("RGBA",(480,640),"blue")).start()
        patch.object(live,"Live",return_value=self.renderer).start()
        patch.object(ui,"area",return_value=(-2560,0,0,1552)).start()
        self.addCleanup(patch.stopall)
        self.pet=ui.Shell(self.root,hidden=True)
        self.pet.animate()
        self.root.update()

    def tearDown(self):
        self.pet.close()
        self.root.destroy()
        self.pet.dialog.close()
        self.pet.voice.close()

    def test_snapshot_visible_only_invalidated_by_drag_and_busy_flag(self):
        p=self.pet
        p.master_image=None
        self.renderer.state[live.STATE]=live.NO_MOUTH
        self.renderer.reference=bytearray(3073)
        p.snapshot_avatar()
        self.assertIsNone(p.dialog.screen.avatar)
        p.hidden=False
        with patch.object(p.root,"winfo_viewable",return_value=True), \
                patch.object(p.root,"winfo_rootx",return_value=p.x), \
                patch.object(p.root,"winfo_rooty",return_value=p.y):
            p.snapshot_avatar()
            self.assertIsNone(p.dialog.screen.avatar)
            self.renderer.reference[0]=1
            p.snapshot_avatar()
        p.hidden=True
        self.assertEqual(p.dialog.screen.avatar.rect,(p.x,p.y,p.x+240,p.y+320))
        p.move(-900,400,ui.area())
        self.assertIsNone(p.dialog.screen.avatar)
        self.renderer.state.append(0)
        p.dialog.pending="等一下"
        p.update_label()
        self.assertEqual(self.renderer.state[live.BUSY],1)
        p.dialog.pending=None
        p.update_label()
        self.assertEqual(self.renderer.state[live.BUSY],0)

    def test_toggle_drag_zoom_and_cleanup(self):
        p=self.pet
        c=p.hit_canvas
        self.assertTrue(c.bind("<ButtonPress-1>") and c.bind("<Button-3>"))
        self.assertTrue(p.hit.bind("<MouseWheel>"))
        self.assertFalse(p.hit.winfo_ismapped())
        p.follow.set(False)
        p.set_follow()
        self.assertEqual(self.renderer.state[live.FOLLOW],0)
        p.move(-900,400,ui.area())
        e=NS(x=100,y=100,x_root=-800,y_root=500,delta=-120)
        p.down(e)
        p.drag(NS(x_root=-850,y_root=550))
        p.up(e)
        self.assertFalse(p.showing)
        self.assertEqual((p.x,p.y),(-950,450))
        self.renderer.place.assert_called_with(-950,450,10)
        with patch.object(p.root,"winfo_containing",return_value=c):
            self.assertEqual(p.wheel(e),"break")
        p.root.after_cancel(p.zoom_timer)
        p.apply_zoom()
        self.assertEqual((p.hit_image.width(),p.hit_step),(216,9))
        p.refresh(True)
        self.assertFalse(c.winfo_exists())
        self.assertIsNone(p.hit)

    def test_game_label_does_not_prevent_input_or_fallback(self):
        p=self.pet
        p.end_live()
        self.renderer.update.return_value=live.STARTING
        p.animate()
        p.view="已就緒"
        self.root.after_cancel(p.timer)
        self.renderer.update.return_value=live.NO_MOUTH
        with patch.object(ui,"load_picture",side_effect=ValueError):
            p.tick()
        self.assertIsNotNone(p.hit_canvas)
        self.assertIsNone(p.hit_image)
        self.assertEqual(p.view,"已就緒")
        self.root.after_cancel(p.timer)
        self.renderer.update.return_value=live.FAILED
        with patch.object(p,"notify"):
            p.tick()
        self.assertIsNone(p.hit)
