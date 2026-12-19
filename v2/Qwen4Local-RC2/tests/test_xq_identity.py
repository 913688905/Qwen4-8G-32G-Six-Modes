"""Synthetic fixtures only. No live desktop, character assets or model required."""
from pathlib import Path
import sys
import unittest
from dataclasses import replace
from PIL import Image,ImageDraw,ImageOps

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
from xq_identity import Avatar,identify,guidance,UNKNOWN,ELSEWHERE
from xq_dialog import Screen
from xq_frame import encode


def fixture():
    im=Image.new("RGBA",(240,320),"#122446")
    pen=ImageDraw.Draw(im)
    pen.ellipse((86,10,148,115),fill="#efeade")
    pen.rectangle((40,155,120,278),fill="#b7dbf8")
    pen.rectangle((140,180,205,312),fill="white")
    return im


class Identity(unittest.TestCase):
    region=(1,-1920,-100,0,980)
    rect=(-240,610,0,930)

    def setUp(self):
        self.im=fixture()
        self.avatar=Avatar.snapshot(self.rect,self.im)

    def frame(self,im):
        canvas=Image.new("RGB",(1920,1080),"#526483")
        canvas.paste(im,(1680,710))
        return encode(canvas)

    def test_negative_origin_without_assuming_slot_or_style(self):
        jpeg=self.frame(self.im)
        self.assertEqual(identify(self.avatar,self.region,jpeg),"螢幕右下的桌寵是你自己。")

    def test_arbitrary_nonhuman_static_shapes_and_same_slot_replacement(self):
        from xq_shell import fitted
        for w,h in ((430,94),(90,450),(200,181)):
            source=Image.new("RGBA",(w,h))
            pen=ImageDraw.Draw(source)
            for i in range(6):
                for j in range(6):
                    pen.rectangle((i*w//7,j*h//7,(i+1)*w//7,(j+1)*h//7),
                                  fill="purple" if (i+j)%2 else "gold")
            tile=fitted(source,240,320,0)
            left=1800-tile.width//2
            top=1030-tile.height
            rect=(left-1920,top-100,left+tile.width-1920,930)
            avatar=Avatar.snapshot(rect,tile)
            canvas=Image.new("RGB",(1920,1080),"#526483")
            canvas.paste(tile,(left,top),tile)
            jpeg=encode(canvas)
            self.assertIn("右下",identify(avatar,self.region,jpeg),(w,h))
            self.assertEqual(identify(avatar,self.region,self.frame(self.im)),UNKNOWN)
            self.assertEqual(identify(self.avatar,self.region,jpeg),UNKNOWN)

    def test_occluded_distractor_and_missing(self):
        for im in (ImageOps.flip(self.im),Image.new("RGB",self.im.size,"#536482")):
            self.assertEqual(identify(self.avatar,self.region,self.frame(im)),UNKNOWN)
        self.im.paste("navy",(0,0,240,150))
        self.assertEqual(identify(self.avatar,self.region,self.frame(self.im)),UNKNOWN)
        self.assertEqual(identify(self.avatar,self.region,b"invalid"),UNKNOWN)
        self.assertEqual(identify(replace(self.avatar,template=b""),self.region,self.frame(self.im)),UNKNOWN)
        self.assertEqual(identify(None,self.region,b""),UNKNOWN)

    def test_other_monitor_and_straddling(self):
        self.assertEqual(identify(self.avatar,(2,0,0,1920,1080),b""),ELSEWHERE)
        self.assertEqual(identify(self.avatar,(2,-48,0,1920,1080),b""),UNKNOWN)
        for status in (UNKNOWN,ELSEWHERE):
            self.assertNotIn("用第一人稱",guidance(status))

    def test_movement_invalidates_even_if_back_in_same_place(self):
        s=Screen()
        s.avatar=replace(self.avatar)
        self.assertIn(UNKNOWN,s.describe(self.avatar,self.region,self.frame(self.im)))
        self.assertIn(UNKNOWN,s.history_prompt("看桌面"))
        self.assertEqual(s.history_prompt("普通對話"),"普通對話")
