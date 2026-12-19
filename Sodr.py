import math, io
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import threading, subprocess, shutil, sys, os, json, urllib.request, zipfile, tempfile, re, hashlib, time
from pathlib import Path

try:
    from build_info import REPO, VERSION   # создаётся при сборке на GitHub
except ImportError:
    REPO, VERSION = "", "dev"

APP_NAME="Sodr"
import base64, random, tkinter.font as tkfont
import assets

BG=PANEL=PANEL2="#18171b"; TEXT=ACCENT="#e6e1d8"; MUTED="#9f9a93"
DIM="#5c5955"; HOVER="#2c2b31"
FONT="Neucha"

def dark_title(win):
    if sys.platform!="win32": return
    try:
        import ctypes
        win.update_idletasks()
        hwnd=ctypes.windll.user32.GetParent(win.winfo_id())
        ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd,20,ctypes.byref(ctypes.c_int(1)),4)
    except Exception: pass

def load_font():
    try:
        APP_DIR.mkdir(parents=True,exist_ok=True)
        path=APP_DIR/"Neucha.ttf"
        if not path.exists(): path.write_bytes(base64.b64decode(assets.FONT))
        if sys.platform=="win32":
            import ctypes
            ctypes.windll.gdi32.AddFontResourceExW(str(path),0x10,0)
    except OSError: pass              # без шрифта программа всё равно работает

def sketch_rect(c,x1,y1,x2,y2,width=2,seed=1,color=TEXT):
    """Два неровных прохода ручкой по прямоугольнику."""
    rnd=random.Random(seed)
    corners=[(x1,y1),(x2,y1),(x2,y2),(x1,y2),(x1,y1)]
    for pass_width in (width,1):
        pts=[]
        for (ax,ay),(bx,by) in zip(corners,corners[1:]):
            for i in range(4):                       # углы точные, середины чуть «гуляют»
                t=i/4; j=0 if i==0 else 1
                pts+=[ax+(bx-ax)*t+j*rnd.uniform(-0.7,0.7),ay+(by-ay)*t+j*rnd.uniform(-0.7,0.7)]
        pts+=[x1,y1]
        c.create_line(*pts,fill=color,width=pass_width,capstyle="round",joinstyle="round",tags="ink")

class SketchButton(tk.Canvas):
    def __init__(self,parent,text,command,k,secondary=False,large=False):
        f=tkfont.Font(family=FONT,size=17 if large else 13)
        w=f.measure(text)+int(38*k); h=f.metrics("linespace")+int((18 if large else 12)*k)
        super().__init__(parent,width=w,height=h,bg=BG,highlightthickness=0,cursor="hand2",takefocus=1)
        self.command=command; self.enabled=True; self.filled=not secondary
        self.w,self.h,self.f,self.text=w,h,f,text
        self.hover=False; self.draw()
        self.bind("<Configure>",self.resized)
        self.bind("<Enter>",lambda e:self.set_hover(True)); self.bind("<Leave>",lambda e:self.set_hover(False))
        for key in ("<Return>","<space>","<ButtonRelease-1>"): self.bind(key,self.click)
        self.bind("<FocusIn>",lambda e:self.set_hover(True)); self.bind("<FocusOut>",lambda e:self.set_hover(False))
    def draw(self):
        self.delete("all"); w,h=self.w,self.h
        ink=TEXT if self.enabled else DIM
        if self.filled: self.create_rectangle(4,4,w-4,h-4,fill=ink,outline=ink)
        elif self.hover and self.enabled: self.create_rectangle(4,4,w-4,h-4,fill=HOVER,outline="")
        sketch_rect(self,4,4,w-4,h-4,3 if self.hover else 2,seed=len(self.text),color=ink)
        self.create_text(w/2,h/2,text=self.text,font=self.f,fill=BG if self.filled else ink)
    def resized(self,e):
        if (e.width,e.height)!=(self.w,self.h): self.w,self.h=e.width,e.height; self.draw()
    def set_hover(self,value): self.hover=value; self.draw()
    def click(self,event):
        inside=str(event.type)!="ButtonRelease" or (0<=event.x<=self.w and 0<=event.y<=self.h)
        if self.enabled and inside: self.command()
    def configure(self,cnf=None,**kw):
        if "state" in kw: self.enabled=kw.pop("state")!="disabled"; self.draw()
        if cnf or kw: return super().configure(cnf,**kw)
APP_DIR=Path(os.environ.get("LOCALAPPDATA",str(Path.home())))/APP_NAME
TOOLS_DIR=APP_DIR/"tools"
FFMPEG_DIR=TOOLS_DIR/"ffmpeg"
YT_DLP_EXE=TOOLS_DIR/"yt-dlp.exe"
FFMPEG_EXE=FFMPEG_DIR/"bin"/"ffmpeg.exe"
FFPROBE_EXE=FFMPEG_DIR/"bin"/"ffprobe.exe"
DENO_DIR=TOOLS_DIR/"deno"
DENO_EXE=DENO_DIR/"deno.exe"

def load_state():
    try: return json.loads((APP_DIR/"state.json").read_text(encoding="utf-8"))
    except (OSError,ValueError): return {}

def save_state(state):
    try: APP_DIR.mkdir(parents=True,exist_ok=True); (APP_DIR/"state.json").write_text(json.dumps(state),encoding="utf-8")
    except OSError: pass

def run_command(args, capture=True):
    try:
        return subprocess.run(args, capture_output=capture, text=True, encoding="utf-8", errors="replace", check=False, creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    except Exception as exc:
        return None

def yt_dlp_version():
    exe=str(YT_DLP_EXE) if YT_DLP_EXE.exists() else shutil.which("yt-dlp")
    if not exe: return None
    r=run_command([exe,"--version"])
    return r.stdout.strip() if r and r.returncode==0 else None

def ffmpeg_version():
    exe=str(FFMPEG_EXE) if FFMPEG_EXE.exists() else shutil.which("ffmpeg")
    if not exe: return None
    r=run_command([exe,"-version"])
    if r and r.returncode==0:
        m=re.search(r"ffmpeg version\s+([^\s]+)",r.stdout)
        return m.group(1) if m else "Установлен"
    return None

def get_latest_yt_dlp():
    req=urllib.request.Request("https://api.github.com/repos/yt-dlp/yt-dlp/releases/latest",headers={"User-Agent":APP_NAME})
    with urllib.request.urlopen(req,timeout=12) as response: data=json.load(response)
    return data.get("tag_name","").lstrip("v")

def install_yt_dlp(progress):
    TOOLS_DIR.mkdir(parents=True,exist_ok=True)
    url="https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp.exe"
    tmp=TOOLS_DIR/"yt-dlp.download"
    def hook(block,size,total):
        if total>0: progress(min(100,block*size*100/total),"Загрузка yt-dlp…")
    urllib.request.urlretrieve(url,tmp,hook)
    tmp.replace(YT_DLP_EXE)
    progress(100,"yt-dlp установлен.")

def install_ffmpeg(progress):
    TOOLS_DIR.mkdir(parents=True,exist_ok=True)
    url="https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-win64-gpl.zip"
    archive=TOOLS_DIR/"ffmpeg.zip"
    def hook(block,size,total):
        if total>0: progress(min(80,block*size*100/total),"Загрузка FFmpeg…")
    urllib.request.urlretrieve(url,archive,hook)
    progress(82,"Распаковка FFmpeg…")
    temp=TOOLS_DIR/"ffmpeg_unpack"
    if temp.exists(): shutil.rmtree(temp,ignore_errors=True)
    temp.mkdir(parents=True)
    with zipfile.ZipFile(archive) as z: z.extractall(temp)
    found=None
    for candidate in temp.glob("*/bin/ffmpeg.exe"):
        found=candidate.parent
        break
    if not found: raise RuntimeError("В архиве не найден ffmpeg.exe.")
    if FFMPEG_DIR.exists(): shutil.rmtree(FFMPEG_DIR,ignore_errors=True)
    FFMPEG_DIR.mkdir(parents=True,exist_ok=True)
    shutil.copy2(found/"ffmpeg.exe",FFMPEG_DIR/"bin_ffmpeg.exe")
    shutil.copy2(found/"ffprobe.exe",FFMPEG_DIR/"bin_ffprobe.exe")
    # maintain executable paths in a simple bin folder
    bin_dir=FFMPEG_DIR/"bin"; bin_dir.mkdir(exist_ok=True)
    shutil.move(str(FFMPEG_DIR/"bin_ffmpeg.exe"),str(bin_dir/"ffmpeg.exe"))
    shutil.move(str(FFMPEG_DIR/"bin_ffprobe.exe"),str(bin_dir/"ffprobe.exe"))
    shutil.rmtree(temp,ignore_errors=True); archive.unlink(missing_ok=True)
    progress(100,"FFmpeg установлен.")

def install_deno(progress):
    DENO_DIR.mkdir(parents=True,exist_ok=True)
    archive=TOOLS_DIR/"deno.zip"
    def hook(block,size,total):
        if total>0: progress(min(90,block*size*100/total),"Загрузка Deno…")
    urllib.request.urlretrieve("https://github.com/denoland/deno/releases/latest/download/deno-x86_64-pc-windows-msvc.zip",archive,hook)
    with zipfile.ZipFile(archive) as z: z.extract("deno.exe",DENO_DIR)
    archive.unlink(missing_ok=True)
    progress(100,"Deno установлен.")

def version_tuple(v): return tuple(int(x) for x in re.findall(r"\d+",v))

def find_update():
    if not (REPO and getattr(sys,"frozen",False)): return None
    req=urllib.request.Request(f"https://api.github.com/repos/{REPO}/releases/latest",headers={"User-Agent":APP_NAME})
    with urllib.request.urlopen(req,timeout=12) as response: data=json.load(response)
    tag=data.get("tag_name","")
    asset=next((a for a in data.get("assets",[]) if a.get("name")=="Sodr.exe"),None)
    if asset and version_tuple(tag)>version_tuple(VERSION): return tag,asset
    return None

def apply_update(asset,progress):
    exe=Path(sys.executable); new=exe.with_suffix(".new"); old=exe.with_suffix(".old")
    def hook(block,size,total):
        if total>0: progress(min(100,block*size*100/total))
    urllib.request.urlretrieve(asset["browser_download_url"],new,hook)
    digest=asset.get("digest") or ""
    ok=new.stat().st_size==asset["size"]
    if ok and digest.startswith("sha256:"): ok=hashlib.sha256(new.read_bytes()).hexdigest()==digest[7:]
    if not ok: new.unlink(); raise RuntimeError("Файл обновления скачался не полностью.")
    old.unlink(missing_ok=True)
    exe.rename(old)                 # запущенный exe в Windows можно переименовать
    try: new.rename(exe)
    except OSError: old.rename(exe); raise
    subprocess.Popen([str(exe)],env={**os.environ,"PYINSTALLER_RESET_ENVIRONMENT":"1"})

def remove_old_exe(tries=20):
    if not getattr(sys,"frozen",False): return
    for _ in range(tries):
        try: Path(sys.executable).with_suffix(".old").unlink(missing_ok=True); return
        except OSError: time.sleep(0.5)

def short(text,n=60): return text if len(text)<=n else text[:n-1]+"…"

def fmt_time(sec):
    sec=int(sec); h,m,x=sec//3600,sec//60%60,sec%60
    return f"{h}:{m:02d}:{x:02d}" if h else f"{m}:{x:02d}"

def load_thumbnail(info):
    """Скачивает обложку и приводит к картинке Pillow (Tk сам не открывает JPEG/WebP)."""
    url=info.get("thumbnail")
    if not url:
        for t in reversed(info.get("thumbnails") or []):
            if t.get("url"): url=t["url"]; break
    if not url or not url.startswith(("http://","https://")): return None
    from PIL import Image
    request=urllib.request.Request(url,headers={"User-Agent":"Mozilla/5.0"})
    with urllib.request.urlopen(request,timeout=10) as r: data=r.read(6_000_000)
    im=Image.open(io.BytesIO(data)).convert("RGB")
    im.thumbnail((480,270))
    return im

def draw_bar(c):
    c.delete("all"); w=max(c.winfo_width(),10); h=max(c.winfo_height(),6)
    c.create_rectangle(1,1,w-1,h-1,outline=TEXT)
    if c.pct>0: c.create_rectangle(3,3,3+(w-6)*c.pct/100,h-3,fill=TEXT,outline="")

class Job:
    """Одна загрузка в очереди: все настройки запоминаются в момент нажатия «Скачать»."""
    def __init__(self,url,title,duration,mode,fmt,quality,start,end,dest,thumb,again):
        self.url,self.title,self.duration=url,title,duration
        self.mode,self.fmt,self.quality,self.start,self.end,self.dest=mode,fmt,quality,start,end,dest
        self.sig=(url,mode,fmt,quality,start,end,dest)
        self.thumb,self.again=thumb,again
        self.state="queued"            # queued / running / done / error / cancelled
        self.real=self.shown=0.0; self.expected=30; self.label="Скачиваю"
        self.error=""; self.proc=None; self.ui=None; self.drawn=None
    @property
    def clip(self): return None if not self.start and self.end is None else (self.start,self.end)
    def summary(self):
        text="Аудио • "+self.fmt if self.mode=="Только аудио" else f"Видео • {self.fmt} • "+("лучшее" if self.quality.startswith("Лучшее") else self.quality)
        if self.clip: text+=f" • {fmt_time(self.start)}–{fmt_time(self.end) if self.end else 'конец'}"
        return text

class TimeInput(tk.Frame):
    """Часы : минуты : секунды со стрелками; 59 + 1 переносится в старший разряд."""
    def __init__(self,parent,caption):
        super().__init__(parent,bg=PANEL)
        self.entries=[]
        tk.Label(self,text=caption,bg=PANEL,fg=TEXT,font=(FONT,14),width=3,anchor="w").grid(row=1,column=0,sticky="w")
        check=(self.register(lambda v:v=="" or (v.isdigit() and len(v)<=4)),"%P")
        for col,(unit,label) in enumerate(((3600,"ч"),(60,"мин"),(1,"сек"))):
            for row,(sign,arrow) in ((0,(1,"▲")),(2,(-1,"▼"))):
                tk.Button(self,text=arrow,command=lambda d=sign*unit:self.step(d),repeatdelay=400,repeatinterval=80,
                          bg=BG,fg=MUTED,activebackground=HOVER,activeforeground=TEXT,relief="flat",bd=0,
                          cursor="hand2",font=(FONT,9),pady=0).grid(row=row,column=col*2+1,sticky="ew")
            e=tk.Entry(self,width=4 if unit==3600 else 3,justify="center",bg=BG,fg=TEXT,insertbackground=TEXT,relief="flat",
                       highlightthickness=2,highlightbackground=DIM,highlightcolor=TEXT,font=(FONT,15),
                       validate="key",validatecommand=check)
            e.insert(0,"00");e.grid(row=1,column=col*2+1)
            e.bind("<FocusOut>",lambda ev:self.show(self.get()))
            e.bind("<Up>",lambda ev,d=unit:self.step(d));e.bind("<Down>",lambda ev,d=unit:self.step(-d))
            tk.Label(self,text=label,bg=PANEL,fg=MUTED,font=(FONT,10)).grid(row=3,column=col*2+1)
            if col<2: tk.Label(self,text=":",bg=PANEL,fg=TEXT,font=(FONT,15)).grid(row=1,column=col*2+2,padx=2)
            self.entries.append(e)
    def get(self):
        h,m,sec=(int(e.get() or 0) for e in self.entries)
        return h*3600+min(m,59)*60+min(sec,59)
    def show(self,total):
        for e,v in zip(self.entries,(total//3600,total//60%60,total%60)):
            e.delete(0,"end");e.insert(0,f"{v:02d}")
    def step(self,delta): self.show(max(0,self.get()+delta))

class Sodr:
    def __init__(self,root):
        self.root=root; root.title("Sodr"); root.configure(bg=BG)
        k=root.winfo_fpixels("1i")/96
        w=min(int(850*k),root.winfo_screenwidth()-40); h=min(int(960*k),root.winfo_screenheight()-90)
        root.geometry(f"{w}x{h}"); root.minsize(min(int(740*k),w),min(int(500*k),h)); self.k=k
        self.busy=False; self.jobs=[]; self.runner_alive=False; self.ticking=False
        self.fetching=False; self.fshown=0.0; self.info_url=None; self.thumb_pil=None; self.thumb_url=None; self.preview_img=None
        self.info=None; self.destination=tk.StringVar(value=str(Path.home()/"Downloads"))
        self.mode=tk.StringVar(value="Видео"); self.format_choice=tk.StringVar(value="MP4"); self.quality=tk.StringVar(value="Лучшее доступное")
        self.status=tk.StringVar(value="Проверка компонентов…"); self.progress=tk.DoubleVar(value=0)
        self._style(); self._build()
        root.update_idletasks()      # окно ровно по содержимому, без пустоты посередине
        need=self.body.winfo_reqheight()+self.footer.winfo_reqheight()+4
        h=min(need,root.winfo_screenheight()-90)
        root.geometry(f"{w}x{h}"); root.minsize(min(int(740*k),w),min(int(420*k),h))
        root.bind_all("<Control-KeyPress>",self.layout_keys)
        dark_title(root)
        root.protocol("WM_DELETE_WINDOW",self.on_close)
        root.after(250,self.startup_check)
        threading.Thread(target=remove_old_exe,daemon=True).start()
        root.after(400,self.check_app_update)
    def layout_keys(self,e):
        # На русской раскладке Tk не узнаёт Ctrl+V: смотрим на код клавиши, а не на букву
        if e.keysym.lower() in ("v","c","x","a"): return None
        event={86:"<<Paste>>",67:"<<Copy>>",88:"<<Cut>>",65:"<<SelectAll>>"}.get(e.keycode)
        if event: e.widget.event_generate(event); return "break"
    def _style(self):
        s=ttk.Style()
        try:s.theme_use("clam")
        except:pass
        ink=dict(bordercolor=TEXT,lightcolor=BG,darkcolor=BG)
        s.configure("TCombobox",fieldbackground=BG,background=BG,foreground=TEXT,arrowcolor=TEXT,padding=5,**ink)
        s.map("TCombobox",fieldbackground=[("disabled",BG),("readonly",BG)],foreground=[("disabled",DIM),("readonly",TEXT)],
              selectbackground=[("readonly",BG)],selectforeground=[("readonly",TEXT)],bordercolor=[("disabled",DIM)],arrowcolor=[("disabled",DIM)])
        s.configure("Horizontal.TProgressbar",troughcolor=BG,background=TEXT,bordercolor=TEXT,lightcolor=TEXT,darkcolor=TEXT,thickness=18)
        s.configure("Vertical.TScrollbar",background=HOVER,troughcolor=BG,arrowcolor=MUTED,bordercolor=BG,lightcolor=HOVER,darkcolor=HOVER)
        s.map("Vertical.TScrollbar",background=[("active",DIM),("disabled",BG)])
        for key,value in (("font",(FONT,13)),("background",BG),("foreground",TEXT),("selectBackground",TEXT),("selectForeground",BG)):
            self.root.option_add("*TCombobox*Listbox."+key,value)
        self.icons=[tk.PhotoImage(data=d) for d in assets.ICONS]
        self.root.iconphoto(True,*self.icons)
    def _body(self):
        self.footer=tk.Frame(self.root,bg=BG);self.footer.pack(side="bottom",fill="x")
        canvas=tk.Canvas(self.root,bg=BG,highlightthickness=0)
        bar=ttk.Scrollbar(self.root,orient="vertical",command=canvas.yview)
        canvas.configure(yscrollcommand=bar.set)
        canvas.pack(side="left",fill="both",expand=True)
        body=tk.Frame(canvas,bg=BG);item=canvas.create_window(0,0,window=body,anchor="nw")
        def sync(e=None):
            canvas.configure(scrollregion=canvas.bbox("all"))
            if body.winfo_reqheight()>canvas.winfo_height()+1:
                if not bar.winfo_ismapped(): bar.pack(side="right",fill="y",before=canvas)
            elif bar.winfo_ismapped(): bar.pack_forget()
        body.bind("<Configure>",sync)
        canvas.bind("<Configure>",lambda e:(canvas.itemconfigure(item,width=e.width),sync()))
        self.body=body;self.canvas=canvas
        def wheel(e):
            if e.widget.winfo_toplevel() is self.root and body.winfo_height()>canvas.winfo_height():
                canvas.yview_scroll(-int(e.delta/120),"units")
        self.root.bind_all("<MouseWheel>",lambda e:wheel(e) if not isinstance(e.widget,str) else None)
        return body
    def heart(self,parent):
        key=min(assets.FRAMES,key=lambda x:abs(x-self.k))
        self.frames=[tk.PhotoImage(data=d) for d in assets.FRAMES[key]]
        label=tk.Label(parent,image=self.frames[0],bg=BG,bd=0,cursor="hand2");label.pack(side="right")
        words=tk.Label(parent,text="",font=(FONT,17),fg=TEXT,bg=BG);words.pack(side="right",padx=12)
        state={"frame":0,"pop":0.0,"hide":None}
        def love(e):
            words.configure(text="Я тебя очень люблю");state["pop"]=time.monotonic()+0.3
            if state["hide"]: words.after_cancel(state["hide"])
            state["hide"]=words.after(4000,lambda:words.configure(text=""))
        label.bind("<Button-1>",love)
        def beat():
            if self.root.state()=="iconic": label.after(500,beat);return   # свёрнуто — не тратим ресурсы
            now=time.monotonic()
            t=now%2.0                                  # два мягких удара раз в 2 секунды
            frame=round(min(1,sum(math.exp(-((t-x)/0.13)**2) for x in (0.25,0.75)))*5)
            if now<state["pop"]: frame=5
            if frame!=state["frame"]: state["frame"]=frame;label.configure(image=self.frames[frame])
            label.after(40,beat)
        beat()
    def _build(self):
        body=self._body()
        h=tk.Frame(body,bg=BG);h.pack(fill="x",padx=28,pady=(12,4))
        self.heart(h)
        tk.Label(h,text="Sodr",font=(FONT,29,"bold"),fg=TEXT,bg=BG).pack(anchor="w")
        tk.Label(h,text="Загрузка видео и аудио • powered by yt-dlp",font=(FONT,13),fg=MUTED,bg=BG).pack(anchor="w",pady=(2,0))
        p=self.panel(body);p.pack(fill="x",padx=28,pady=5)
        tk.Label(p,text="ССЫЛКА НА МЕДИА",font=(FONT,12,"bold"),fg=MUTED,bg=PANEL).pack(anchor="w")
        row=tk.Frame(p,bg=PANEL);row.pack(fill="x",pady=(8,0))
        self.url_var=tk.StringVar(); self.url_var.trace_add("write",self.url_changed)
        self.url=tk.Entry(row,textvariable=self.url_var,bg=PANEL2,fg=TEXT,insertbackground=TEXT,relief="flat",highlightthickness=2,highlightbackground=TEXT,highlightcolor=TEXT,font=(FONT,14));self.url.pack(side="left",fill="both",expand=True,ipady=9,padx=(0,10))
        self.button(row,"Получить информацию",self.fetch_info).pack(side="right",fill="y")
        self.info_row=tk.Frame(p,bg=PANEL);self.info_row.pack(fill="x",pady=(12,0))
        self.preview=tk.Label(self.info_row,bg=PANEL,bd=0,highlightthickness=2,highlightbackground=TEXT)
        self.details=tk.Label(self.info_row,text="Информация о видео появится здесь.",bg=PANEL,fg=MUTED,font=(FONT,13),anchor="w",justify="left")
        self.details.pack(side="left",fill="x",expand=True)
        self.info_row.bind("<Configure>",lambda e:self.details.configure(wraplength=max(200,e.width-(int(240*self.k) if self.preview.winfo_ismapped() else 0))))
        op=self.panel(body);op.pack(fill="x",padx=28,pady=5)
        tk.Label(op,text="ПАРАМЕТРЫ ЗАГРУЗКИ",font=(FONT,12,"bold"),fg=MUTED,bg=PANEL).pack(anchor="w")
        g=tk.Frame(op,bg=PANEL);g.pack(fill="x",pady=(10,0))
        self.field(g,"Тип",self.mode,["Видео","Только аудио"],0)
        self.quality_cb=self.field(g,"Качество",self.quality,["Лучшее доступное","2160p (4K)","1440p","1080p","720p","480p","360p"],1)
        self.format_cb=self.field(g,"Формат",self.format_choice,["MP4","MKV","WebM"],2)
        self.mode.trace_add("write",self.mode_changed)
        cp=self.panel(body);cp.pack(fill="x",padx=28,pady=5)
        self.clip_panel(cp)
        fp=self.panel(body);fp.pack(fill="x",padx=28,pady=5)
        tk.Label(fp,text="ПАПКА СОХРАНЕНИЯ",font=(FONT,12,"bold"),fg=MUTED,bg=PANEL).pack(anchor="w")
        fr=tk.Frame(fp,bg=PANEL);fr.pack(fill="x",pady=(8,0))
        tk.Entry(fr,textvariable=self.destination,bg=PANEL2,fg=TEXT,insertbackground=TEXT,relief="flat",highlightthickness=2,highlightbackground=TEXT,highlightcolor=TEXT,font=(FONT,13)).pack(side="left",fill="both",expand=True,ipady=8,padx=(0,10))
        self.button(fr,"Выбрать папку",self.choose_folder,True).pack(side="right",fill="y")
        self.qpanel=self.panel(body)
        head=tk.Frame(self.qpanel,bg=PANEL);head.pack(fill="x")
        tk.Label(head,text="ОЧЕРЕДЬ",font=(FONT,12,"bold"),fg=MUTED,bg=PANEL).pack(side="left")
        tk.Button(head,text="Убрать завершённые",command=self.clear_finished,bg=BG,fg=MUTED,activebackground=HOVER,activeforeground=TEXT,relief="flat",bd=0,font=(FONT,11),cursor="hand2").pack(side="right")
        self.qbody=tk.Frame(self.qpanel,bg=PANEL);self.qbody.pack(fill="x",pady=(10,0))
        bp=self.panel(self.footer);bp.pack(fill="x",padx=28,pady=(6,2))
        tk.Label(bp,textvariable=self.status,bg=PANEL,fg=MUTED,font=(FONT,13),anchor="w").pack(fill="x")
        self.bar=ttk.Progressbar(bp,variable=self.progress,maximum=100,style="Horizontal.TProgressbar");self.bar.pack(fill="x",pady=(10,12))
        br=tk.Frame(bp,bg=PANEL);br.pack(fill="x")
        self.download_btn=self.button(br,"Скачать",self.download,large=True);self.download_btn.pack(side="left",fill="y")
        self.button(br,"Открыть папку",self.open_folder,True).pack(side="left",fill="y",padx=10)
        self.button(br,"Проверить компоненты",lambda:self.startup_check(True),True).pack(side="right",fill="y")
        tk.Label(self.footer,text=f"Загружайте материалы, на которые у вас есть права. • версия {VERSION}",bg=BG,fg=MUTED,font=(FONT,11)).pack(pady=(0,4))
    def clip_panel(self,cp):
        tk.Label(cp,text="ФРАГМЕНТ (по нулям — всё видео)",font=(FONT,12,"bold"),fg=MUTED,bg=PANEL).pack(anchor="w")
        row=tk.Frame(cp,bg=PANEL);row.pack(anchor="w",pady=(4,0))
        for attr,label in (("start","С"),("end","По")):
            box=TimeInput(row,label);box.pack(side="left",padx=(0,40));setattr(self,attr,box)
    def panel(self,parent):
        frame=tk.Frame(parent,bg=PANEL,padx=20,pady=11)
        c=tk.Canvas(frame,bg=PANEL,highlightthickness=0)
        c.place(x=0,y=0,relwidth=1,relheight=1,bordermode="outside")
        def draw(e):
            c.delete("ink"); sketch_rect(c,5,5,e.width-6,e.height-6,seed=7)
        c.bind("<Configure>",draw)
        return frame
    def button(self,parent,label,command,secondary=False,large=False):
        return SketchButton(parent,label,command,self.k,secondary,large)
    def field(self,parent,label,var,values,col):
        box=tk.Frame(parent,bg=PANEL);box.grid(row=0,column=col,sticky="ew",padx=(0,12))
        tk.Label(box,text=label,bg=PANEL,fg=MUTED,font=(FONT,12)).pack(anchor="w",pady=(0,5))
        cb=ttk.Combobox(box,textvariable=var,values=values,state="readonly",font=(FONT,13));cb.pack(fill="x");parent.columnconfigure(col,weight=1);return cb
    def mode_changed(self,*args):
        vals=["MP4","MKV","WebM"] if self.mode.get()=="Видео" else ["MP3","WAV","FLAC","M4A"]
        self.format_cb.configure(values=vals);self.format_choice.set(vals[0])
        if self.mode.get()=="Видео": self.quality.set("Лучшее доступное");self.quality_cb.configure(state="readonly")
        else: self.quality.set("—");self.quality_cb.configure(state="disabled")
    def startup_check(self,force=False):
        self.status.set("Проверяю компоненты…")
        threading.Thread(target=self.check_worker,args=(force,),daemon=True).start()
    def check_worker(self,force=False):
        state=load_state()
        current=None
        if YT_DLP_EXE.exists():
            stamp=YT_DLP_EXE.stat().st_mtime
            if state.get("stamp")==stamp: current=state.get("version")
        if not current:
            current=yt_dlp_version()
            if current and YT_DLP_EXE.exists(): state.update(stamp=YT_DLP_EXE.stat().st_mtime,version=current)
        latest=state.get("latest")
        if force or not latest or time.time()-state.get("checked",0)>12*3600:
            try: latest=get_latest_yt_dlp(); state.update(latest=latest,checked=time.time())
            except Exception: pass
        save_state(state)
        rows=[]
        if not current: rows.append(("yt-dlp","Не установлен",True))
        elif latest and version_tuple(latest)>version_tuple(current): rows.append(("yt-dlp",f"{current} → {latest}",True))
        if not (FFMPEG_EXE.exists() or shutil.which("ffmpeg")): rows.append(("FFmpeg","Не установлен",True))
        if not (DENO_EXE.exists() or shutil.which("deno")): rows.append(("Deno (нужен для YouTube)","Не установлен",True))
        def done():
            if rows: self.show_components(rows)
            else: self.status.set("Всё установлено и актуально." if force else "Готово к работе.")
        self.root.after(0,done)
    def show_components(self,rows):
        missing=rows
        win=tk.Toplevel(self.root);win.title("Проверка компонентов — Sodr");win.resizable(False,False);dark_title(win);win.configure(bg=BG);win.transient(self.root);win.grab_set()
        tk.Label(win,text="Компоненты Sodr",font=(FONT,21,"bold"),fg=TEXT,bg=BG).pack(anchor="w",padx=20,pady=(20,8))
        tk.Label(win,text="Нужно установить или обновить:",font=(FONT,12),fg=MUTED,bg=BG,wraplength=470,justify="left").pack(anchor="w",padx=20)
        listbox=tk.Frame(win,bg=PANEL,padx=14,pady=12);listbox.pack(fill="x",padx=20,pady=15)
        for name,version,need in rows:
            line=tk.Frame(listbox,bg=PANEL);line.pack(fill="x",pady=4)
            tk.Label(line,text=name,font=(FONT,13,"bold"),fg=TEXT,bg=PANEL).pack(side="left")
            tk.Label(line,text=version,fg=TEXT if need else MUTED,bg=PANEL,font=(FONT,12)).pack(side="right")
        actions=tk.Frame(win,bg=BG);actions.pack(fill="x",padx=20,pady=5)
        self.button(actions,"Установить / обновить",lambda:self.run_updates(win,missing),large=True).pack(side="left")
        self.button(actions,"Закрыть",win.destroy,True).pack(side="right")
        self.status.set("Проверка компонентов завершена.")
    def run_updates(self,win,items):
        win.destroy()
        update=tk.Toplevel(self.root);update.title("Установка компонентов — Sodr");update.minsize(int(500*self.k),int(280*self.k));dark_title(update);update.configure(bg=BG);update.transient(self.root);update.grab_set()
        tk.Label(update,text="Установка и обновление",font=(FONT,19,"bold"),fg=TEXT,bg=BG).pack(anchor="w",padx=20,pady=(20,10))
        msg=tk.StringVar(value="Подготовка…")
        tk.Label(update,textvariable=msg,fg=MUTED,bg=BG).pack(anchor="w",padx=20,pady=5)
        bar=tk.DoubleVar(value=0);ttk.Progressbar(update,variable=bar,maximum=100,style="Horizontal.TProgressbar").pack(fill="x",padx=20,pady=12)
        log=tk.Text(update,height=4,bg=PANEL2,fg=TEXT,relief="solid",bd=2,font=("Consolas",9));log.pack(fill="both",expand=True,padx=20,pady=(0,15))
        def progress(v,s):
            self.root.after(0,lambda:bar.set(v));self.root.after(0,lambda:msg.set(s));self.root.after(0,lambda:(log.insert("end",s+"\n"),log.see("end")))
        self.busy=True
        def worker():
            try:
                for name,_,_ in items:
                    if name=="yt-dlp":install_yt_dlp(progress)
                    elif name=="FFmpeg":install_ffmpeg(progress)
                    elif name.startswith("Deno"):install_deno(progress)
                progress(100,"Установка завершена.")
                self.root.after(0,lambda:messagebox.showinfo("Sodr","Компоненты установлены или обновлены."))
            except Exception as e:
                progress(0,"Ошибка: "+str(e))
                self.root.after(0,lambda:messagebox.showerror("Ошибка установки",str(e)))
            finally:
                self.busy=False
                self.root.after(0,lambda:self.status.set("Проверка/установка компонентов завершена."))
        threading.Thread(target=worker,daemon=True).start()
    # ---------- превью ----------
    def url_changed(self,*args):
        if self.info is not None and self.url.get().strip()!=self.info_url:
            self.info=None; self.thumb_pil=None
            self.preview.pack_forget(); self.preview_img=None
            self.details.configure(text="Информация о видео появится здесь.",fg=MUTED)
    def fit_window(self):
        self.root.update_idletasks()
        need=self.body.winfo_reqheight()+self.footer.winfo_reqheight()+4
        h=min(need,self.root.winfo_screenheight()-90)
        if h>self.root.winfo_height(): self.root.geometry(f"{self.root.winfo_width()}x{h}")
    def show_preview(self,url,im):
        if url!=self.info_url or self.url.get().strip()!=url: return
        from PIL import ImageTk
        self.thumb_pil,self.thumb_url=im,url
        pic=im.copy(); pic.thumbnail((int(224*self.k),int(126*self.k)))
        self.preview_img=ImageTk.PhotoImage(pic)
        self.preview.configure(image=self.preview_img)
        self.preview.pack(side="left",padx=(0,14),before=self.details)
        self.fit_window()
    def preview_worker(self,url,info):
        try: im=load_thumbnail(info)
        except Exception: im=None
        if im: self.root.after(0,lambda:self.show_preview(url,im))

    # ---------- получение информации ----------
    def fetch_info(self):
        url=self.url.get().strip()
        if not url:messagebox.showwarning("Нет ссылки","Вставьте ссылку на видео.");return
        exe=str(YT_DLP_EXE) if YT_DLP_EXE.exists() else shutil.which("yt-dlp")
        if not exe:messagebox.showerror("yt-dlp отсутствует","Откройте «Проверить компоненты» и установите yt-dlp.");return
        self.fetching=True;self.fshown=0.0;self.progress.set(0);self.status.set("Получаю информацию…");self.ensure_tick()
        threading.Thread(target=self.fetch_worker,args=(url,exe),daemon=True).start()
    def fetch_done(self,ok,text):
        self.fetching=False
        if not any(j.state=="running" for j in self.jobs): self.progress.set(100 if ok else 0)
        self.status.set(text)
    def fetch_worker(self,url,exe):
        try:
            cmd=[exe,"--encoding","utf-8","--no-playlist","-J","--no-warnings","--skip-download",url]
            r=run_command(cmd)
            if not r or r.returncode!=0:raise RuntimeError((r.stderr if r else "Не удалось запустить yt-dlp"))
            info=json.loads(r.stdout);self.info=info;self.info_url=url
            dur=info.get("duration");duration=fmt_time(dur) if dur else "—"
            count=sum(1 for f in info.get("formats",[]) if f.get("height"))
            self.root.after(0,lambda:self.details.configure(text=f"{info.get('title','Без названия')}\nДлительность: {duration} • Видео-потоков: {count}",fg=TEXT))
            self.root.after(0,lambda:self.fetch_done(True,"Информация получена. Можно скачивать."))
            threading.Thread(target=self.preview_worker,args=(url,info),daemon=True).start()
        except Exception as e:
            text=str(e)[-900:]
            self.root.after(0,lambda:(self.fetch_done(False,"Ошибка."),messagebox.showerror("Ошибка получения информации",text)))

    # ---------- очередь ----------
    def active_jobs(self): return any(j.state in ("queued","running") for j in self.jobs)
    def ensure_tick(self):
        if not self.ticking: self.ticking=True; self.tick()
    def tick(self):
        running=next((j for j in self.jobs if j.state=="running"),None)
        if running:
            j=running
            j.shown=max(j.shown,j.real)
            # настоящих цифр нет или они застыли — понемногу ползём по оценке
            ceiling=min(99,j.real+8) if j.real else 95
            if ceiling>j.shown: j.shown+=(ceiling-j.shown)*min(1,0.2/j.expected*1.5)
            total=len(self.jobs); number=sum(1 for x in self.jobs if x.state in ("done","error"))+1
            head=f"Скачиваю {number} из {total}: {short(j.title,32)}" if total>1 else j.label
            self.progress.set(j.shown);self.status.set(f"{head} — {j.shown:.0f}%")
        if self.fetching:
            self.fshown+=(95-self.fshown)*0.04
            if not running: self.progress.set(self.fshown);self.status.set(f"Получаю информацию: {self.fshown:.0f}%")
        for j in self.jobs: self.update_row(j)
        if running or self.fetching: self.root.after(200,self.tick)
        else: self.ticking=False
    def update_row(self,j,force=False):
        if not j.ui: return
        pct=100 if j.state=="done" else int(j.shown)
        mark=(j.state,pct)
        if mark==j.drawn and not force: return
        j.drawn=mark
        text={"queued":"В очереди","running":f"{pct}%","done":"Готово","error":"Ошибка","cancelled":"Отменено"}[j.state]
        j.ui["status"].configure(text=text,fg=TEXT if j.state in ("running","done") else MUTED,cursor="hand2" if j.state=="error" else "")
        j.ui["bar"].pct=pct if j.state in ("running","done") else 0; draw_bar(j.ui["bar"])
    def show_error(self,j):
        if j.state=="error": messagebox.showerror("Ошибка загрузки",f"{j.title}\n\n{j.error}")
    def add_row(self,j):
        r=tk.Frame(self.qbody,bg=PANEL);r.pack(fill="x",pady=(0,8));j.row=r
        if j.thumb is not None:
            from PIL import ImageTk
            pic=j.thumb.copy();pic.thumbnail((int(80*self.k),int(45*self.k)))
            j.photo=ImageTk.PhotoImage(pic)
            tk.Label(r,image=j.photo,bg=PANEL,bd=0,highlightthickness=1,highlightbackground=DIM).pack(side="left",padx=(0,12))
        info=tk.Frame(r,bg=PANEL);info.pack(side="left",fill="x",expand=True)
        tk.Label(info,text=short(j.title,58),font=(FONT,13),fg=TEXT,bg=PANEL,anchor="w").pack(fill="x")
        tk.Label(info,text=j.summary(),font=(FONT,11),fg=MUTED,bg=PANEL,anchor="w").pack(fill="x")
        bar=tk.Canvas(info,height=int(10*self.k),bg=PANEL,highlightthickness=0);bar.pack(fill="x",pady=(5,0));bar.pct=0
        bar.bind("<Configure>",lambda e:draw_bar(bar))
        status=tk.Label(r,text="",font=(FONT,12),bg=PANEL,width=9,anchor="e");status.pack(side="left",padx=8)
        status.bind("<Button-1>",lambda e:self.show_error(j))
        tk.Button(r,text="×",command=lambda:self.remove_job(j),bg=BG,fg=TEXT,activebackground=HOVER,activeforeground=TEXT,relief="flat",bd=0,font=(FONT,16),cursor="hand2",width=2).pack(side="left")
        j.ui={"bar":bar,"status":status};self.update_row(j,True)
        if not self.qpanel.winfo_ismapped(): self.qpanel.pack(fill="x",padx=28,pady=5)
        self.fit_window();self.root.update_idletasks();self.canvas.yview_moveto(1.0)   # показать очередь
    def kill_job(self,j):
        p=j.proc
        if p and p.poll() is None:
            if sys.platform=="win32": subprocess.run(["taskkill","/PID",str(p.pid),"/T","/F"],capture_output=True,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
            else: p.kill()
    def remove_job(self,j):
        if j.state=="running": j.state="cancelled"; self.kill_job(j)
        elif j.state=="queued": j.state="cancelled"
        if j in self.jobs: self.jobs.remove(j)
        if j.row: j.row.destroy()
        if not self.jobs: self.qpanel.pack_forget()
        if not self.active_jobs() and not self.fetching: self.progress.set(0); self.status.set("Готово к работе.")
    def clear_finished(self):
        for j in list(self.jobs):
            if j.state in ("done","error","cancelled"): self.remove_job(j)
    def on_close(self):
        if self.active_jobs() and not messagebox.askyesno("Sodr","Идёт загрузка или в очереди есть задания.\nЗакрыть программу? Загрузки прервутся."): return
        for j in self.jobs: self.kill_job(j)
        self.root.destroy()
    def download(self):
        if not self.info or self.url.get().strip()!=self.info_url:messagebox.showinfo("Сначала информация","Сначала нажмите «Получить информацию».");return
        dest=self.destination.get().strip()
        if not dest:messagebox.showwarning("Папка не выбрана","Выберите папку.");return
        start,end=self.start.get(),self.end.get() or None
        dur=self.info.get("duration")
        if end is not None and end<=start: messagebox.showwarning("Фрагмент","Конец фрагмента должен быть позже начала.");return
        if dur and start>=dur: messagebox.showwarning("Фрагмент","Начало фрагмента позже конца видео.");return
        url=self.url.get().strip()
        sig=(url,self.mode.get(),self.format_choice.get(),self.quality.get(),start,end,dest)
        same=[j for j in self.jobs if j.sig==sig and j.state in ("queued","running","done")]
        if same:
            question=("Это уже скачано с такими же настройками.\nСкачать ещё раз?","Скачать повторно?") if same[-1].state=="done" else ("Такая загрузка уже есть в очереди.\nДобавить ещё раз?","Уже в очереди")
            if not messagebox.askyesno(question[1],question[0]): return
        if (start or end is not None) and not (FFMPEG_EXE.exists() or shutil.which("ffmpeg")):
            messagebox.showwarning("Нужен FFmpeg","Для фрагмента установите FFmpeg («Проверить компоненты»).");return
        os.makedirs(dest,exist_ok=True)
        thumb=self.thumb_pil if self.thumb_url==url else None
        job=Job(url,self.info.get("title") or "Без названия",dur,sig[1],sig[2],sig[3],start,end,dest,thumb,bool(same))
        self.jobs.append(job);self.add_row(job)
        self.status.set(f"Добавлено в очередь: {short(job.title,40)}")
        self.kick()
    def kick(self):
        if self.runner_alive or not any(j.state=="queued" for j in self.jobs): return
        self.runner_alive=True
        threading.Thread(target=self.run_queue,daemon=True).start()
    def run_queue(self):
        try:
            while True:
                while self.busy: time.sleep(0.5)          # идёт установка компонентов
                job=next((j for j in list(self.jobs) if j.state=="queued"),None)
                if not job: break
                self.run_job(job)
        finally:
            self.runner_alive=False
            self.root.after(0,self.kick)                  # вдруг добавили задание в последний момент
    def job_finished(self,j):
        self.update_row(j,True)
        if j.state=="error": self.status.set(f"Ошибка: {short(j.title,36)} (подробности — в очереди)")
        if not self.active_jobs() and not self.fetching:
            self.progress.set(100 if j.state=="done" else 0)
            if j.state=="done": self.status.set("Готово. Все загрузки завершены." if len(self.jobs)>1 else "Готово. Файл сохранён.")
    def run_job(self,j):
        exe=str(YT_DLP_EXE) if YT_DLP_EXE.exists() else shutil.which("yt-dlp")
        if not exe:
            j.state="error";j.error="yt-dlp не установлен. Откройте «Проверить компоненты».";self.root.after(0,self.job_finished,j);return
        clip=j.clip
        length=((j.end or j.duration or 0)-j.start) if clip else 0      # длина фрагмента в секундах
        j.expected=max(5,length*0.7+8 if clip else min(600,(j.duration or 240)/6))
        j.state="running";j.label="Скачиваю";self.root.after(0,self.ensure_tick)
        args=[exe,"--newline","--no-playlist","-N","4","--no-warnings","--encoding","utf-8","-o",os.path.join(j.dest,"%(title)s.%(ext)s")]
        if j.mode=="Только аудио":
            args+=["-f","bestaudio/best","-x","--audio-format",j.fmt.lower()]
        else:
            height={"2160p (4K)":2160,"1440p":1440,"1080p":1080,"720p":720,"480p":480,"360p":360}.get(j.quality)
            limit=f"[height<={height}]" if height else ""
            selector=f"bestvideo{limit}+bestaudio/best{limit}/best"
            if j.fmt=="WebM": selector=f"bestvideo[ext=webm]{limit}+bestaudio[ext=webm]/best[ext=webm]{limit}"
            args+=["-f",selector,"--merge-output-format",j.fmt.lower()]
        if j.again: args+=["--force-overwrites"]
        if FFMPEG_EXE.exists(): args+=["--ffmpeg-location",str(FFMPEG_EXE.parent)]
        if clip:
            a,b=clip
            tag=f"{int(a)}-{int(b) if b is not None else 'end'}"
            args[args.index("-o")+1]=os.path.join(j.dest,f"%(title)s [{tag}].%(ext)s")
            args+=["--download-sections",f"*{a}-{b if b is not None else 'inf'}","--force-keyframes-at-cuts"]
        args+=[j.url]
        try:
            errors=[]; streams=1; current=0
            j.proc=proc=subprocess.Popen(args,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding="utf-8",errors="replace",creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
            for line in proc.stdout:
                if line.startswith("ERROR"): errors.append(line.strip())
                found=re.search(r"Downloading \d+ format\(s\): (\S+)",line)
                if found: streams=found[1].count("+")+1
                if line.startswith("[download] Destination"): current+=1
                percent=re.search(r"\[download\]\s+(\d+(?:\.\d+)?)%",line)
                done=re.search(r"time=(\d+):(\d\d):(\d\d(?:\.\d+)?)",line)
                value=None
                if percent and not clip:
                    part=float(percent[1])/100
                    if streams>1: value=part*78 if current<=1 else 78+part*12    # видео, потом звук
                    else: value=part*90
                elif done and length:
                    value=min(1,(int(done[1])*3600+int(done[2])*60+float(done[3]))/length)*95
                elif line.startswith(("[Merger]","[ExtractAudio]","[VideoConvertor]","[Fixup")):
                    value=92; j.label="Обрабатываю"
                if value is not None: j.real=max(j.real,value)
            code=proc.wait()
            if j.state=="cancelled": return
            if code: raise RuntimeError("\n".join(errors[-3:])[:900] or f"yt-dlp завершился с кодом {code}.")
            j.state="done";j.real=j.shown=100
        except Exception as e:
            if j.state=="cancelled": return
            j.state="error";j.error=str(e)
        self.root.after(0,self.job_finished,j)
    def check_app_update(self):
        def worker():
            try:
                found=find_update()
                if not found: return
                tag,asset=found
                while self.busy or self.active_jobs(): time.sleep(1)     # обновляемся, когда очередь пуста
                self.busy=True
                self.root.after(0,lambda:self.download_btn.configure(state="disabled"))
                apply_update(asset,lambda p:self.root.after(0,lambda:(self.progress.set(p),self.status.set(f"Обновляю Sodr до {tag}: {p:.0f}%"))))
                self.root.after(0,self.root.destroy)
            except Exception as e:
                text=f"Не удалось обновить программу: {e}"
                self.busy=False
                self.root.after(0,lambda:(self.status.set(text),self.download_btn.configure(state="normal")))
        threading.Thread(target=worker,daemon=True).start()
    def choose_folder(self):
        d=filedialog.askdirectory(initialdir=self.destination.get())
        if d:self.destination.set(d)
    def open_folder(self):
        p=self.destination.get()
        if os.path.isdir(p):
            if sys.platform=="win32":os.startfile(p)
            elif sys.platform=="darwin":subprocess.Popen(["open",p])
            else:subprocess.Popen(["xdg-open",p])
        else:messagebox.showwarning("Папка не найдена","Папка ещё не существует.")

if __name__=="__main__":
    os.environ["PATH"]=os.pathsep.join([str(DENO_DIR),str(FFMPEG_EXE.parent),os.environ.get("PATH","")])
    if sys.platform=="win32":   # без этого Windows растягивает окно и текст мылится
        import ctypes
        try: ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception: ctypes.windll.user32.SetProcessDPIAware()
    os.environ["PYINSTALLER_RESET_ENVIRONMENT"]="1"   # yt-dlp.exe тоже собран PyInstaller
    load_font()
    root=tk.Tk();Sodr(root);root.mainloop()
