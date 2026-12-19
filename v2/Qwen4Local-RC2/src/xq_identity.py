"""Match only the pet's own current rectangle in an already authorized frame."""
from dataclasses import dataclass
from io import BytesIO
import math


SIZE = (24,32)
TEMPLATE_BYTES = SIZE[0]*SIZE[1]*4
UNKNOWN = "這張圖無法確認你的桌寵形象。不要把畫面中的人物認作自己。"
ELSEWHERE = "你的桌寵分身在另一個螢幕，不在這張圖裡。畫面裡的人物不是你。"


@dataclass(frozen=True)
class Avatar:
    rect: tuple
    template: bytes

    @classmethod
    def snapshot(cls,rect,preview):
        from PIL import Image
        # A small immutable copy of the local asset. No Tk objects on the worker.
        small=preview.resize(SIZE,Image.Resampling.LANCZOS)
        return cls(rect,small.convert("RGBA").tobytes())


def agrees(reference,sample):
    """Split actual opaque pixels along the longer axis, independent of anatomy."""
    if len(reference)!=TEMPLATE_BYTES:
        return False
    indices=[i for i,a in enumerate(reference[3::4]) if a>=248]
    mid=len(indices)//2
    if mid<24:
        return False
    width=SIZE[0]
    xs=[i%width for i in indices]
    if max(xs)-min(xs)>indices[-1]//width-indices[0]//width:
        indices.sort(key=lambda i:i%width)
    for group in (indices[:mid],indices[mid:]):
        errors=[]
        for i in group:
            r,g,bl=reference[4*i:4*i+3]
            x,y,z=sample[3*i:3*i+3]
            errors.append((abs(r-x)+abs(g-y)+abs(bl-z),(r+2*g+bl)/4,(x+2*y+z)/4))
        if sum(e for e,_,_ in errors)>3*len(group)*34:
            return False
        # Allow local animation without exempting any fixed region of the image.
        errors.sort()
        _,a,b=zip(*errors[:len(group)-len(group)//8])
        n=len(a)
        u=sum(a)/n
        v=sum(b)/n
        spread=math.sqrt(sum((p-u)**2 for p in a)*sum((p-v)**2 for p in b))
        if spread<100*n or sum((p-u)*(q-v) for p,q in zip(a,b))<.65*spread:
            return False
    return True


def identify(avatar,region,jpeg):
    """Return only fixed vocabulary. No visual data, absolute position or OCR in history."""
    if avatar is None:
        return UNKNOWN
    from PIL import Image
    _,l,t,r,b=region
    x,y,right,bottom=avatar.rect
    if right<=l or bottom<=t or x>=r or y>=b:
        return ELSEWHERE
    if not (l<=x<right<=r and t<=y<bottom<=b):
        return UNKNOWN
    try:
        with Image.open(BytesIO(jpeg),formats=("JPEG",)) as im:
            if im.width>1024 or im.height>768:
                return UNKNOWN
            sx=im.width/(r-l)
            sy=im.height/(b-t)
            box=((x-l)*sx,(y-t)*sy,(right-l)*sx,(bottom-t)*sy)
            w,h=box[2]-box[0],box[3]-box[1]
            # A wide or narrow skin can have ample detail on only one axis.
            if min(w,h)<12 or w*h<SIZE[0]*SIZE[1]:
                return UNKNOWN
            tile=im.resize(SIZE,Image.Resampling.LANCZOS,box=box)
            if not agrees(avatar.template,tile.convert("RGB").tobytes()):
                return UNKNOWN
    except (ValueError,OSError):
        return UNKNOWN
    col=int(3*((x+right)/2-l)/(r-l))
    row=int(3*((y+bottom)/2-t)/(b-t))
    place=(("左上","上方","右上"),("左側","中央","右側"),("左下","下方","右下"))[row][col]
    return f"螢幕{place}的桌寵是你自己。"


def guidance(identity):
    if identity in (UNKNOWN,ELSEWHERE):
        return ("本機視窗核對結果："+identity+"即使長得很像，也不能說「是我」。"
                "如被問及是不是你，請簡短說明核對結果。其他問題照常回答。")
    return ("桌寵定位："+identity+"被問到自己時用第一人稱回答，勿把遊戲或影片人物當作自己。"
            "其他問題直接回答，不必特意介紹自己。")
