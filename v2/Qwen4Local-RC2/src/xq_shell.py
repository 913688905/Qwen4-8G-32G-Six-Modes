"""Xiaoqian desktop shell for Windows. The idle window does not start the model."""
import ctypes
import ctypes.wintypes as wt
from pathlib import Path
import queue
import sys
import threading
import tkinter as tk

if __name__ == "__main__" or __name__ == "__mp_main__":
    sys.path.insert(0,str(Path(__file__).resolve().parent))
from xq_dialog import Dialog, view_question
from xq_voice import Voice, save
import xq_live as live

KEY, INK, MUTED, MINT = "#010203","#F5F7FF","#B8C1DF","#78E7D4"
PANEL, FIELD, EDGE, LILAC = "#171D32","#242E49","#46516F","#B7ACFF"
FONT = "Microsoft JhengHei UI"
W,H = live.W,live.H
PW,PH = 344,332


def rounded(c,x,y,x2,y2,r,color):
    points=(x+r,y,x2-r,y,x2,y,x2,y+r,x2,y2-r,x2,y2,x2-r,y2,x+r,y2,x,y2,x,y2-r,x,y+r,x,y)
    return c.create_polygon(points, smooth=True, splinesteps=20,fill=color,outline="")


def surface(parent):
    c = tk.Canvas(parent,highlightthickness=0,bd=0,bg=KEY)
    c.pack(fill="both",expand=True)
    return c


def floating(win):
    win.withdraw()
    win.overrideredirect(True)
    win.configure(bg=KEY)
    win.wm_attributes("-transparentcolor",KEY,"-topmost",True,"-toolwindow",True)


def badge(c,q):
    # Placeholder drawn once. No tick loop or GPU context.
    x,y = W//2,H-61
    outline = "#30435E"
    c.create_oval(x-39,y+36,x+39,y+43,fill=outline,outline="")
    c.create_line(x,y-31,x+10,y-49,fill=outline,width=4)
    c.create_oval(x+6,y-55,x+18,y-43,fill=MINT,outline=outline,width=2)
    for dx in (-38,38):
        c.create_oval(x+dx-7,y-10,x+dx+7,y+15,fill=LILAC,outline=outline,width=3)
    rounded(c,x-40,y-34,x+40,y+34,30,outline)
    rounded(c,x-37,y-31,x+37,y+31,28,"#E8E7FF" if not q else "#E3FFF9")
    rounded(c,x-31,y-21,x+31,y+19,18,"#252F50")
    for dx in (-13,13):
        c.create_oval(x+dx-3,y-9,x+dx+3,y+2,fill=MINT,outline="")
        c.create_line(x+dx-4,y+7,x+dx+4,y+7,fill="#FFA9BD",width=2)
    c.create_arc(x-5,y,x+5,y+8,start=190,extent=160,style="arc",outline=INK,width=2)
    c.create_text(x,y+24,text="✦",fill=outline,font=("Segoe UI Symbol",-10))
    for dx,dy in ((-53,-29),(48,-42)):
        c.create_text(x+dx,y+dy,text="✦",fill=MINT if dx>0 else LILAC,font=("Segoe UI Symbol",-18))


def load_picture(slot):
    file = live.asset(live.slot_dir(slot),"preview.png",".png")
    from PIL import Image,ImageOps
    with Image.open(file,formats=("PNG",)) as im:
        # Keep at most one 480 x 640 master instead of decoding the full PNG per notch.
        return ImageOps.contain(im.convert("RGBA"),live.dimensions(live.MAX_STEP),
                                Image.Resampling.LANCZOS)


def fitted(master,width,height,pad):
    from PIL import Image
    rgba=master.copy()
    rgba.thumbnail((width-2*pad,height),Image.Resampling.LANCZOS)
    rgba.putalpha(rgba.getchannel("A").point(lambda value:255 if value>=108 else 0))
    if not rgba.getbbox():
        raise ValueError("empty image")
    return rgba


def picture(c,master,width,height,pad):
    from PIL import ImageTk
    rgba=fitted(master,width,height,pad)
    photo=ImageTk.PhotoImage(rgba,master=c)
    c.create_image(width//2,height,image=photo,anchor="s")
    return photo


def area(x=None,y=None):
    user=ctypes.windll.user32
    r=wt.RECT()
    if x is None or y is None:
        if not user.SystemParametersInfoW(48,0,ctypes.byref(r),0):
            raise OSError("work area")
    else:
        class Info(ctypes.Structure):
            _fields_=[("cbSize",wt.DWORD),("monitor",wt.RECT),("work",wt.RECT),("flags",wt.DWORD)]
        user.MonitorFromPoint.restype=wt.HANDLE
        info=Info(ctypes.sizeof(Info))
        handle=user.MonitorFromPoint(wt.POINT(x,y),2)
        if not handle or not user.GetMonitorInfoW(wt.HANDLE(handle),ctypes.byref(info)):
            return area()
        r=info.work
    return r.left,r.top,r.right,r.bottom


def place(win,w,h,x,y):
    # "+-20" is a signed position in Windows virtual desktop coordinates.
    win.geometry(f"{w}x{h}+{int(x)}+{int(y)}")


def no_activate(win):
    # The layered window belongs to Tk's outer wrapper, not its child canvas.
    win.update_idletasks()
    user=ctypes.windll.user32
    user.GetParent.restype=wt.HWND
    hwnd=wt.HWND(user.GetParent(wt.HWND(win.winfo_id())))
    if not hwnd:
        return False
    style=user.GetWindowLongW(hwnd,-20)
    user.SetWindowLongW(hwnd,-20,style|0x08000000)  # WS_EX_NOACTIVATE
    return bool(user.GetWindowLongW(hwnd,-20)&0x08000000)


class Shell:
    def __init__(self, root, dialog=None, voice=None, *, hidden=False):
        self.root=root
        self.hidden=hidden
        self.dialog=dialog or Dialog()
        # No default speaker, system voice enumeration or preference I/O.
        self.voice=voice if voice is not None else Voice(None,catalog=None,prefs=None)
        self.closed=False
        self.showing=False
        self.speech=tk.BooleanVar(root,False)
        self.slot=tk.StringVar(root,"girl")
        self.follow=tk.BooleanVar(root,True)
        self.hit=self.hit_canvas=self.hit_image=None
        self.hit_step=None
        self.live=self.photo=self.press=None
        self.timer=self.speech_timer=None
        self.speech_epoch=0
        self.settings_box=self.persist_timer=None
        self.catalog_thread=None
        self.catalog_data=queue.SimpleQueue()
        self.choices=None
        self.minimal=False
        self.view="待機"
        self.status="只在送出時喚醒"
        root.title("小千")
        floating(root)
        self.c=surface(root)
        self.master_image=None
        self.step=self.wanted=live.DEFAULT_STEP
        self.remainder=0
        self.zoom_timer=None
        self.set_dimensions(self.step)
        root.bind("<MouseWheel>",self.wheel,add="+")
        root.bind("<Unmap>",self.invalidate_avatar,add="+")
        self.bind_pointer(self.c)
        self.panel=tk.Toplevel(root)
        floating(self.panel)
        self.panel.title("小千 · 本機對話")
        self.build_panel()
        self.actions=tk.Menu(root,tearoff=False,font=(FONT,10))
        a=self.actions
        a.add_command(label="聊天 / 收起",command=self.toggle)
        a.add_separator()
        for title,key in (("日常版","girl"),("Q 版","chibi")):
            a.add_radiobutton(label=title,value=key,variable=self.slot,command=self.refresh)
        a.add_command(label="載入 Live2D",command=self.animate)
        a.add_checkbutton(label="Live2D 視線跟隨滑鼠",variable=self.follow,command=self.set_follow)
        a.add_command(label="重讀靜態圖",command=lambda:self.refresh(False))
        a.add_command(label="恢復原大小（100%）",command=self.reset_zoom)
        a.add_command(label="精簡為小名牌",command=lambda:self.refresh(True))
        a.add_separator()
        if self.voice.provider:
            a.add_command(label="聲音與音量…",command=self.open_sound)
            a.add_checkbutton(label="朗讀完整回覆",variable=self.speech,command=self.mute_changed)
            a.add_command(label="試聽語音",command=self.preview)
            a.add_command(label="停止朗讀",command=self.silence)
            a.add_separator()
        a.add_command(label="清除本輪對話",command=self.clear)
        a.add_command(label="回到主螢幕",command=self.reset_pos)
        a.add_command(label="結束小千",command=self.close)
        root.protocol("WM_DELETE_WINDOW",self.close)
        self.panel.protocol("WM_DELETE_WINDOW",self.toggle)
        self.panel.bind("<Escape>",lambda _:self.hide_sound() if self.settings_box else self.toggle())
        self.reset_pos()
        self.refresh()
        if not hidden:
            root.deiconify()

    def bind_pointer(self,canvas):
        canvas.bind("<ButtonPress-1>",self.down)
        canvas.bind("<B1-Motion>",self.drag)
        canvas.bind("<ButtonRelease-1>",self.up)
        canvas.bind("<Button-3>",self.menu)

    def set_follow(self):
        if self.live and len(self.live.state)>live.FOLLOW:
            self.live.state[live.FOLLOW]=int(self.follow.get())

    def position_hit(self):
        # GLFW passes through all input. Tk receives it only on this silhouette.
        place(self.hit,self.width,self.height,self.x,self.y)
        if self.hit_step==self.step:
            return
        c=self.hit_canvas
        c.delete("all")
        self.hit_image=None
        try:
            if self.master_image is None:
                self.master_image=load_picture(self.slot.get())
            self.hit_image=picture(c,self.master_image,self.width,self.height,self.pad)
        except (OSError,ValueError,ImportError,tk.TclError):
            # Third-party models may be supplied without a still image.
            w,h=self.width,self.height
            c.create_oval(w*.34,h*.18,w*.66,h*.76,fill=PANEL,outline="")
        self.hit_step=self.step

    def start_hit(self):
        self.hit=tk.Toplevel(self.root)
        floating(self.hit)
        self.hit.title("小千 · 角色互動")
        self.hit.wm_attributes("-alpha",.01)
        self.hit_canvas=surface(self.hit)
        self.bind_pointer(self.hit_canvas)
        self.hit.bind("<MouseWheel>",self.wheel,add="+")
        self.position_hit()
        if not self.hidden and no_activate(self.hit):
            self.hit.deiconify()
            no_activate(self.hit)

    def reset_pos(self):
        l,t,r,b=area()
        self.move(r-self.width-20,b-self.dock-24,(l,t,r,b))

    def set_dimensions(self,step):
        self.step=step
        image_w,self.height=live.dimensions(step)
        self.width=max(image_w,168)
        self.pad=(self.width-image_w)//2
        self.dock=self.height+44

    def wheel(self,e):
        if self.closed or self.press or self.minimal or not e.delta:
            return
        target=self.root.winfo_containing(e.x_root,e.y_root)
        if target is None or target not in (self.c,self.hit_canvas):
            return
        if self.remainder*e.delta<0:
            self.remainder=0
        self.remainder+=e.delta
        steps=int(self.remainder/120)
        self.remainder-=steps*120
        target=max(live.MIN_STEP,min(live.MAX_STEP,self.wanted+steps))
        if (target==live.MIN_STEP and e.delta<0) or (target==live.MAX_STEP and e.delta>0):
            self.remainder=0
        if target!=self.wanted:
            self.wanted=target
            if self.zoom_timer is None:
                self.zoom_timer=self.root.after(45,self.apply_zoom)
        return "break"

    def cancel_zoom(self):
        if self.zoom_timer is not None:
            self.root.after_cancel(self.zoom_timer)
            self.zoom_timer=None
        self.wanted=self.step
        self.remainder=0

    def reset_zoom(self):
        self.cancel_zoom()
        self.wanted=live.DEFAULT_STEP
        self.apply_zoom()

    def apply_zoom(self):
        self.zoom_timer=None
        if self.closed or self.wanted==self.step:
            return
        cx,foot=self.x+self.width//2,self.y+self.dock
        rect=area(cx,foot-22)
        l,t,r,b=rect
        limit=max(live.MIN_STEP,min(live.MAX_STEP,(r-l)*10//W,(b-t-44)*10//H))
        self.wanted=min(self.wanted,limit)
        self.set_dimensions(self.wanted)
        self.move(cx-self.width//2,foot-self.dock,rect)
        self.draw(keep_status=True)

    def move(self,x,y,rect):
        self.invalidate_avatar()
        l,t,r,b=rect
        self.x=max(l,min(x,r-self.width))
        self.y=max(t,min(y,b-self.dock))
        place(self.root,self.width,self.dock,self.x,self.y)
        if self.live:
            self.live.place(self.x+self.pad,self.y,self.step)
        if self.hit:
            self.position_hit()
        if self.showing:
            px=self.x-PW-8 if self.x-PW-8>=l else self.x+self.width+8
            place(self.panel,PW,PH,max(l,min(px,r-PW)),max(t,min(self.y+self.dock-PH,b-PH)))

    def down(self,e):
        self.cancel_zoom()
        self.press=(e.x_root,e.y_root,self.x,self.y,False)

    def drag(self,e):
        if not self.press:
            return
        x,y,ox,oy,moved=self.press
        if moved or abs(e.x_root-x)+abs(e.y_root-y)>5:
            self.press=(x,y,ox,oy,True)
            self.move(ox+e.x_root-x,oy+e.y_root-y,area(e.x_root,e.y_root))

    def up(self,e):
        if self.press and not self.press[4]:
            if e.y>=self.height and e.x>=self.width//2+40:
                self.menu(e)
            else:
                self.toggle()
        self.press=None

    def menu(self,e):
        self.actions.tk_popup(e.x_root,e.y_root)

    def draw(self,keep_status=False):
        previous=self.view
        c=self.c
        c.delete("all")
        self.photo=None
        if not self.minimal and not self.live:
            try:
                if self.master_image is None:
                    self.master_image=load_picture(self.slot.get())
                self.photo=picture(c,self.master_image,self.width,self.height,self.pad)
                self.view="靜態圖"
            except (OSError,ValueError,ImportError,tk.TclError):
                badge(c,self.slot.get()=="chibi")
                c.scale("all",W//2,H,self.step/10,self.step/10)
                c.move("all",(self.width-W)//2,self.height-H)
                self.view="Q 版" if self.slot.get()=="chibi" else "待機"
        if keep_status:
            self.view=previous
        x,y=self.width//2,self.height
        rounded(c,x-80,y+2,x+80,y+42,20,EDGE)
        rounded(c,x-79,y+3,x+79,y+41,19,PANEL)
        self.lamp=c.create_oval(x-65,y+18,x-57,y+26,fill=MINT,outline="")
        c.create_text(x-48,y+21,text="小千",fill=INK,anchor="w",font=(FONT,-15,"bold"))
        self.info=c.create_text(x+13,y+22,text="",fill=MUTED,font=(FONT,-12))
        c.create_text(x+57,y+20,text="⋯",fill=INK,font=("Segoe UI Symbol",-18))
        self.update_label()

    def update_label(self):
        busy=bool(self.dialog.pending)
        if self.live and len(self.live.state)>live.BUSY:
            self.live.state[live.BUSY]=int(busy)
        self.c.itemconfigure(self.info,text="思考中" if busy else self.view)
        self.c.itemconfigure(self.lamp,fill=LILAC if busy else MINT)
        self.pc.itemconfigure(self.note,text=self.status)
        self.look.configure(state="disabled" if busy or self.settings_box else "normal")

    def refresh(self, minimal=False):
        self.cancel_zoom()
        self.master_image=None
        self.end_live()
        self.minimal=minimal
        self.view="省電"
        self.draw()

    def end_live(self):
        self.invalidate_avatar()
        if self.hit:
            self.hit.destroy()
            self.hit=self.hit_canvas=self.hit_image=None
            self.hit_step=self.press=None
        if self.timer:
            self.root.after_cancel(self.timer)
            self.timer=None
        if self.live:
            self.live.close()
            self.live=None

    def animate(self):
        self.end_live()
        self.master_image=None
        self.minimal=False
        try:
            self.live=live.Live(self.slot.get(),self.x+self.pad,self.y,step=self.step)
            self.set_follow()
        except Exception:
            self.draw()
            self.notify("請確認角色資料夾中有一份完整的 Live2D 模型和貼圖。可先使用 preview.png。")
            return
        self.view="載入中"
        self.draw()
        self.tick()

    def tick(self):
        self.timer=None
        if self.closed or not self.live:
            return
        state=self.live.update(self.x+self.pad,self.y,self.voice.level)
        if state==live.FAILED:
            self.refresh()
            self.notify("Live2D 無法顯示，已回到靜態模式。請檢查模型、選裝元件和顯示環境。")
            return
        if state in (live.ACTIVE,live.NO_MOUTH) and not self.hit:
            self.start_hit()
        if state in (live.ACTIVE,live.NO_MOUTH) and self.view=="載入中":
            self.view="Live2D"
            self.update_label()
            if state==live.NO_MOUTH and self.voice.provider:
                self.notify("模型已載入，但未綁定 ParamMouthOpenY，這個形象暫時沒有說話口型。")
        self.timer=self.root.after(75 if self.voice.level or state==live.STARTING else 400,self.tick)

    def build_panel(self):
        c=self.pc=surface(self.panel)
        rounded(c,0,0,PW,PH,20,EDGE)
        rounded(c,1,1,PW-1,PH-1,20,PANEL)
        c.create_text(17,23,text="小千",fill=INK,anchor="w",font=(FONT,-17,"bold"))
        self.note=c.create_text(61,24,text="",fill=MUTED,anchor="w",font=(FONT,-12))
        if self.voice.provider:
            sound=c.create_text(200,24,text="聲音",fill=LILAC,font=(FONT,-13,"bold"))
            c.tag_bind(sound,"<Button-1>",lambda _:self.open_sound())
        self.look=tk.Button(self.panel,text="看桌面",command=lambda:self.send(look=True),
                            bg=FIELD,fg=MINT,activebackground=EDGE,activeforeground=INK,
                            font=(FONT,-13,"bold"),cursor="hand2",bd=0,relief="flat")
        c.create_window(261,24,window=self.look,width=68,height=28)
        cross=c.create_text(319,23,text="×",fill=INK,font=("Segoe UI",-24))
        c.tag_bind(cross,"<Button-1>",lambda _:self.toggle())
        c.create_line(16,46,PW-16,46,fill=EDGE)
        self.text=tk.Text(self.panel,bg=PANEL,fg=INK,relief="flat",bd=0,highlightthickness=0,
                          font=(FONT,-15),wrap="char",spacing2=3,selectbackground=EDGE,
                          cursor="arrow",state="disabled")
        c.create_window(17,58,anchor="nw",window=self.text,width=PW-34,height=203)
        for tag,col in (("你",LILAC),("小千",MINT),("提示",MUTED)):
            self.text.tag_config(tag,foreground=col,font=(FONT,-12,"bold"),spacing1=3,spacing3=2)
        rounded(c,13,274,331,319,14,FIELD)
        self.entry=tk.Entry(self.panel,bg=FIELD,fg=INK,insertbackground=MINT,bd=0,relief="flat",
                            font=(FONT,-15),highlightthickness=0,disabledbackground=FIELD,disabledforeground=MUTED)
        c.create_window(24,296,anchor="w",window=self.entry,width=237,height=30)
        self.entry.bind("<Return>",lambda _:self.send())
        self.button=tk.Button(self.panel,text="送出",command=self.send,bg=MINT,fg=PANEL,
                              activebackground="#A1F7E8",activeforeground=PANEL,bd=0,
                              font=(FONT,-14,"bold"),cursor="hand2",relief="flat")
        c.create_window(296,296,window=self.button,width=51,height=30)
        self.line("小千","我在。想聊點什麼？")
        self.line("提示","按「看桌面」或輸入這句話，只看一次滑鼠所在的螢幕。")

    def toggle(self):
        self.showing=not self.showing
        if self.showing:
            self.move(self.x,self.y,area(self.x+self.width//2,self.y+self.height))
            if not self.hidden:
                self.panel.deiconify()
                self.panel.lift()
                self.entry.focus_set()
        else:
            self.hide_sound()
            self.panel.withdraw()

    def open_sound(self):
        if not self.voice.provider:
            return
        if self.settings_box:
            self.hide_sound()
            return
        if not self.showing:
            self.toggle()
        from tkinter import ttk
        f=self.settings_box=tk.Frame(self.panel,bg=PANEL)
        self.update_label()
        f.place(x=9,y=49,width=PW-18,height=PH-59)
        f.lift()
        f.focus_set()
        def label(text,x,y,col=INK,size=14):
            a=tk.Label(f,text=text,bg=PANEL,fg=col,font=(FONT,-size),anchor="w")
            a.place(x=x,y=y)
            return a
        def button(title,command,x,width):
            tk.Button(f,text=title,command=command,bg=FIELD,fg=INK,activebackground=EDGE,
                      activeforeground=INK,relief="flat",bd=0,cursor="hand2",
                      font=(FONT,-14)).place(x=x,y=223,width=width,height=37)
        label("小千的聲音",10,8,MINT)
        self.picker=ttk.Combobox(f,state="disabled",font=(FONT,-13))
        self.picker.place(x=11,y=38,width=303,height=31)
        self.picker.set("正在讀取本機語音…")
        self.picker.bind("<<ComboboxSelected>>",self.pick_voice)
        label("朗讀音量",10,86)
        self.percent=label(f"{self.voice.volume} %",265,86,MINT)
        self.slider=tk.Scale(f,from_=0,to=100,orient="horizontal",showvalue=False,
                             bg=PANEL,highlightthickness=0,sliderrelief="flat",sliderlength=20,
                             troughcolor=EDGE,activebackground=MINT,bd=0)
        self.slider.set(self.voice.volume)
        self.slider.configure(bg=LILAC,command=self.set_volume)
        self.slider.place(x=12,y=118,width=301,height=20)
        self.tip=label("只調整小千，不改系統和遊戲的音量。",10,146,MUTED,12)
        tk.Checkbutton(f,text="自動朗讀新回覆",variable=self.speech,command=self.mute_changed,
                       bg=PANEL,fg=INK,selectcolor=FIELD,activebackground=PANEL,activeforeground=INK,
                       font=(FONT,-14)).place(x=8,y=177)
        button("試聽",self.preview,11,92)
        button("停止",self.silence,111,92)
        button("回到聊天",self.hide_sound,211,103)
        if self.choices is None and self.catalog_thread is None:
            def fetch():
                try:
                    data=list(self.voice.catalog())
                except Exception:
                    data=[]
                self.catalog_data.put(data)
            self.catalog_thread=threading.Thread(target=fetch,name="xq-voices",daemon=True)
            self.catalog_thread.start()
            self.root.after(50,self.collect)
        elif self.choices is not None:
            self.populate()

    def collect(self):
        try:
            values=self.catalog_data.get_nowait()
        except queue.Empty:
            self.root.after(80,self.collect)
            return
        self.catalog_thread=None
        self.choices=[("","系統預設聲音"),*values]
        if self.settings_box:
            self.populate()

    def populate(self):
        self.picker.configure(values=[name for _,name in self.choices],state="readonly")
        match=next((i for i,(key,_) in enumerate(self.choices) if key==self.voice.voice_id),None)
        if match is None:
            self.picker.set("之前的聲音已不可用，請重新選擇")
        else:
            self.picker.current(match)
        if len(self.choices)<2:
            self.tip.configure(text="找不到本機語音，請確認 Windows 語音套件。")

    def pick_voice(self,event=None):
        i=self.picker.current()
        if i>=0:
            self.silence()
            self.voice.voice_id=self.choices[i][0]
            self.persist()

    def set_volume(self,value):
        self.voice.volume=max(0,min(100,int(float(value))))
        if self.voice.volume==0:
            self.silence()
        self.percent.configure(text=f"{self.voice.volume} %")
        if self.persist_timer:
            self.root.after_cancel(self.persist_timer)
        self.persist_timer=self.root.after(350,self.persist)

    def persist(self):
        if self.persist_timer:
            self.root.after_cancel(self.persist_timer)
            self.persist_timer=None
        if self.voice.prefs:
            try:
                save(self.voice.voice_id,self.voice.volume,self.voice.prefs)
            except (OSError,ValueError):
                self.line("提示","未能儲存語音偏好，本次調整仍然有效。")

    def hide_sound(self):
        if self.settings_box:
            self.settings_box.destroy()
            self.settings_box=None
            self.update_label()
            if self.persist_timer:
                self.persist()
            self.entry.focus_set()

    def line(self,who,value):
        box=self.text
        box.configure(state="normal")
        box.insert("end",who+"\n",who)
        box.insert("end",value+"\n\n")
        if int(box.index("end-1c").split(".")[0])>180:
            box.delete("1.0","end-140lines")
        box.see("end")
        box.configure(state="disabled")

    def notify(self,message):
        self.hide_sound()
        self.line("提示",message)
        if not self.showing:
            self.toggle()

    def silence(self):
        self.speech_epoch+=1
        self.voice.stop()
        if self.live:
            self.live.state[live.MOUTH]=0

    def preview(self):
        self.silence()
        self.play("你好，我是小千。Hello!","zh-TW")

    def play(self,text,locale):
        if self.voice.play(text,locale):
            if self.speech_timer:
                self.root.after_cancel(self.speech_timer)
            self.check_voice()

    def check_voice(self):
        self.speech_timer=None
        if self.live:
            self.live.state[live.MOUTH]=self.voice.level
        if self.voice.worker and self.voice.worker.is_alive():
            self.speech_timer=self.root.after(80,self.check_voice)
        elif self.voice.failed:
            self.notify("無法朗讀，請在 Windows 確認已安裝可用的系統語音。")

    def toggle_voice(self):
        if not self.voice.provider:
            return
        self.speech.set(not self.speech.get())
        self.mute_changed()

    def mute_changed(self):
        self.silence()
        self.update_label()

    def clear(self):
        if self.dialog.pending:
            self.notify("等這次回覆結束再清除，或直接結束小千。")
            return
        self.silence()
        self.dialog.history.clear()
        self.text.configure(state="normal")
        self.text.delete("1.0","end")
        self.text.configure(state="disabled")
        self.line("小千","我們重新聊吧。")

    def invalidate_avatar(self,event=None):
        if event is None or event.widget is self.root:
            self.dialog.screen.avatar=None

    def snapshot_avatar(self):
        """Publish immutable asset and physical coordinates from the Tk thread."""
        from xq_identity import Avatar
        self.invalidate_avatar()
        if self.hidden or self.minimal or not self.root.winfo_viewable():
            return
        x,y=self.root.winfo_rootx(),self.root.winfo_rooty()
        if (x,y)!=(self.x,self.y):
            return
        if self.live:
            if self.live.state[live.STATE] in (live.ACTIVE,live.NO_MOUTH) and self.live.reference[0]:
                rect=x+self.pad,y,x+self.width-self.pad,y+self.height
                self.dialog.screen.avatar=Avatar(rect,bytes(self.live.reference[1:]))
        elif self.photo is not None and self.master_image is not None:
            im=fitted(self.master_image,self.width,self.height,self.pad)
            left=x+self.width//2-im.width//2
            bottom=y+self.height
            self.dialog.screen.avatar=Avatar.snapshot((left,bottom-im.height,left+im.width,bottom),im)

    def prepare_turn(self,look):
        prompt=self.entry.get().strip()
        if self.dialog.pending or self.settings_box or (not prompt and not look):
            return
        if len(prompt)>1000:
            self.notify("一次請輸入 1000 字以內。")
            return
        question=view_question(prompt)
        if question is None and not look:
            return prompt,None
        if question is None:
            question=prompt or view_question("看桌面")
            prompt="看桌面"+("，"+prompt if prompt else "")
        if len(question)>500:
            self.notify("看桌面時，請把問題縮短到 500 字以內。")
            return
        screen=self.dialog.screen
        remaining=screen.remaining()
        if remaining:
            self.notify(f"每分鐘最多看一次，還要等 {remaining} 秒。")
            return
        import xq_frame
        selected=xq_frame.selection(self.panel)
        if not selected:
            self.notify("請讓聊天窗保持在前景，把滑鼠停在想看的螢幕，再按 Enter。")
            return
        self.snapshot_avatar()
        return prompt,(screen,selected,question)

    def send(self,*,look=False):
        turn=self.prepare_turn(look)
        if not turn:
            return
        prompt,view=turn
        self.silence()
        self.turn=self.speech_epoch
        options={"view":view} if view else {}
        if not self.dialog.send(prompt,self.speech.get() and self.voice.volume>0,**options):
            return
        self.line("你",prompt)
        self.status="正在看畫面" if view else "正在本機回覆"
        self.entry.configure(state="disabled")
        self.button.configure(state="disabled")
        self.update_label()
        self.root.after(80,self.poll)

    def poll(self):
        if self.closed:
            return
        result=self.dialog.receive()
        if result is None:
            self.root.after(100,self.poll)
            return
        status,reply,audio,locale=result
        self.entry.configure(state="normal")
        self.button.configure(state="normal")
        self.status="本機對話"
        if status in ("ok","partial"):
            self.line("小千",reply)
            self.entry.delete(0,"end")
            if status=="partial":
                self.line("提示","回覆未完。")
            elif self.turn==self.speech_epoch and self.speech.get() and audio:
                self.play(audio,locale)
        else:
            self.line("提示",reply)
        self.update_label()

    def close(self):
        if self.closed:
            return
        self.closed=True
        self.cancel_zoom()
        self.hide_sound()
        self.panel.withdraw()
        self.root.withdraw()
        self.silence()
        self.end_live()
        self.root.quit()


def main():
    from xq_frame import physical_dpi
    physical_dpi()
    # A second double-click must not leave two model hosts on top of one another.
    kernel=ctypes.WinDLL("kernel32",use_last_error=True)
    create=kernel.CreateMutexW
    create.restype=wt.HANDLE
    create.argtypes=(ctypes.c_void_p,wt.BOOL,wt.LPCWSTR)
    ctypes.set_last_error(0)
    keeper=create(None,False,"Local\\Qwen4Local.Xiaoqian.Shell.1")
    if not keeper or ctypes.get_last_error()==183:
        return
    root=tk.Tk()
    pet=Shell(root)
    try:
        if sys.argv[1:2]==["--live"]:
            slot,x,y,step=sys.argv[2:]
            if slot not in ("girl","chibi") or not live.MIN_STEP<=int(step)<=live.MAX_STEP:
                raise ValueError("invalid avatar or size")
            pet.slot.set(slot)
            pet.set_dimensions(int(step))
            pet.wanted=pet.step
            pet.move(int(x),int(y),area(int(x)+pet.width//2,int(y)+pet.height//2))
            pet.animate()
        root.mainloop()
    finally:
        pet.close()
        root.destroy()
        pet.voice.close()
        pet.dialog.close()
        kernel.CloseHandle(wt.HANDLE(keeper))


if __name__=="__main__":
    main()
