import math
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

BG=PANEL=PANEL2="#ffffff"; TEXT=ACCENT="#141212"; MUTED="#57514f"
FONT="Neucha"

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
        for (ax,ay),(bx,by) in zip(corners,corners[1:]):
            pts=[]
            for i in range(5):
                t=i/4
                pts+=[ax+(bx-ax)*t+rnd.uniform(-1.8,1.8),ay+(by-ay)*t+rnd.uniform(-1.8,1.8)]
            c.create_line(*pts,fill=color,width=pass_width,smooth=True,capstyle="round",tags="ink")

class SketchButton(tk.Canvas):
    def __init__(self,parent,text,command,k,secondary=False,large=False):
        f=tkfont.Font(family=FONT,size=17 if large else 13)
        w=f.measure(text)+int(38*k); h=f.metrics("linespace")+int((18 if large else 12)*k)
        super().__init__(parent,width=w,height=h,bg=BG,highlightthickness=0,cursor="hand2",takefocus=1)
        self.command=command; self.enabled=True; self.filled=not secondary
        self.w,self.h,self.f,self.text=w,h,f,text
        self.hover=False; self.draw()
        self.bind("<Enter>",lambda e:self.set_hover(True)); self.bind("<Leave>",lambda e:self.set_hover(False))
        for key in ("<Return>","<space>","<ButtonRelease-1>"): self.bind(key,self.click)
        self.bind("<FocusIn>",lambda e:self.set_hover(True)); self.bind("<FocusOut>",lambda e:self.set_hover(False))
    def draw(self):
        self.delete("all"); w,h=self.w,self.h
        ink=TEXT if self.enabled else "#aaa4a1"
        if self.filled: self.create_rectangle(4,4,w-4,h-4,fill=ink,outline=ink)
        elif self.hover and self.enabled: self.create_rectangle(4,4,w-4,h-4,fill="#ecebe8",outline="")
        sketch_rect(self,4,4,w-4,h-4,3 if self.hover else 2,seed=len(self.text),color=ink)
        self.create_text(w/2,h/2,text=self.text,font=self.f,fill="#ffffff" if self.filled else ink)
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

def parse_time(text):
    text=text.strip().replace(",",".")
    if not text: return None
    if not re.fullmatch(r"(\d+:){0,2}\d+(\.\d+)?",text): raise ValueError(f"Не понимаю время «{text}». Примеры: 90, 1:30, 1:02:05")
    total=0.0
    for part in text.split(":"): total=total*60+float(part)
    return total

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

class Sodr:
    def __init__(self,root):
        self.root=root; root.title("Sodr"); root.configure(bg=BG)
        k=root.winfo_fpixels("1i")/96
        w=min(int(850*k),root.winfo_screenwidth()-40); h=min(int(960*k),root.winfo_screenheight()-90)
        root.geometry(f"{w}x{h}"); root.minsize(min(int(740*k),w),min(int(500*k),h)); self.k=k
        self.busy=False; self.start=tk.StringVar(); self.end=tk.StringVar()
        self.info=None; self.destination=tk.StringVar(value=str(Path.home()/"Downloads"))
        self.mode=tk.StringVar(value="Видео"); self.format_choice=tk.StringVar(value="MP4"); self.quality=tk.StringVar(value="Лучшее доступное")
        self.status=tk.StringVar(value="Проверка компонентов…"); self.progress=tk.DoubleVar(value=0)
        self._style(); self._build()
        root.after(250,self.startup_check)
        threading.Thread(target=remove_old_exe,daemon=True).start()
        root.after(400,self.check_app_update)
    def _style(self):
        s=ttk.Style()
        try:s.theme_use("clam")
        except:pass
        ink=dict(bordercolor=TEXT,lightcolor=BG,darkcolor=BG)
        s.configure("TCombobox",fieldbackground=BG,background=BG,foreground=TEXT,arrowcolor=TEXT,padding=5,**ink)
        s.map("TCombobox",fieldbackground=[("disabled",BG),("readonly",BG)],foreground=[("disabled","#aaa4a1"),("readonly",TEXT)],
              selectbackground=[("readonly",BG)],selectforeground=[("readonly",TEXT)],bordercolor=[("disabled","#aaa4a1")],arrowcolor=[("disabled","#aaa4a1")])
        s.configure("Horizontal.TProgressbar",troughcolor=BG,background=TEXT,bordercolor=TEXT,lightcolor=TEXT,darkcolor=TEXT,thickness=18)
        s.configure("Vertical.TScrollbar",background=BG,troughcolor="#ecebe8",arrowcolor=TEXT,**ink)
        for key,value in (("font",(FONT,13)),("background",BG),("foreground",TEXT),("selectBackground",TEXT),("selectForeground",BG)):
            self.root.option_add("*TCombobox*Listbox."+key,value)
        self.icons=[tk.PhotoImage(data=d) for d in assets.ICONS]
        self.root.iconphoto(True,*self.icons)
    def _body(self):
        self.footer=tk.Frame(self.root,bg=BG);self.footer.pack(side="bottom",fill="x")
        canvas=tk.Canvas(self.root,bg=BG,highlightthickness=0)
        bar=ttk.Scrollbar(self.root,orient="vertical",command=canvas.yview)
        canvas.configure(yscrollcommand=bar.set)
        bar.pack(side="right",fill="y");canvas.pack(side="left",fill="both",expand=True)
        body=tk.Frame(canvas,bg=BG);item=canvas.create_window(0,0,window=body,anchor="nw")
        body.bind("<Configure>",lambda e:canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>",lambda e:canvas.itemconfigure(item,width=e.width))
        def wheel(e):
            if e.widget.winfo_toplevel() is self.root and body.winfo_height()>canvas.winfo_height():
                canvas.yview_scroll(-int(e.delta/120),"units")
        self.root.bind_all("<MouseWheel>",lambda e:wheel(e) if not isinstance(e.widget,str) else None)
        return body
    def heart(self,parent):
        key=min(assets.FRAMES,key=lambda x:abs(x-self.k))
        self.frames=[tk.PhotoImage(data=d) for d in assets.FRAMES[key]]
        label=tk.Label(parent,image=self.frames[0],bg=BG,bd=0);label.pack(side="right")
        def beat():
            t=time.monotonic()%1.2                    # два удара, потом пауза
            pulse=min(1,sum(math.exp(-((t-x)/0.07)**2) for x in (0.15,0.42)))
            label.configure(image=self.frames[round(pulse*5)])
            label.after(33,beat)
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
        self.url=tk.Entry(row,bg=PANEL2,fg=TEXT,insertbackground=TEXT,relief="flat",highlightthickness=2,highlightbackground=TEXT,highlightcolor=TEXT,font=(FONT,14));self.url.pack(side="left",fill="x",expand=True,ipady=10,padx=(0,10))
        self.button(row,"Получить информацию",self.fetch_info).pack(side="right")
        self.details=tk.Label(p,text="Информация о видео появится здесь.",bg=PANEL,fg=MUTED,font=(FONT,13),anchor="w",justify="left");self.details.pack(fill="x",pady=(12,0))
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
        tk.Entry(fr,textvariable=self.destination,bg=PANEL2,fg=TEXT,insertbackground=TEXT,relief="flat",highlightthickness=2,highlightbackground=TEXT,highlightcolor=TEXT,font=(FONT,13)).pack(side="left",fill="x",expand=True,ipady=8,padx=(0,10))
        self.button(fr,"Выбрать папку",self.choose_folder,True).pack(side="right")
        bp=self.panel(self.footer);bp.pack(fill="x",padx=28,pady=(6,2))
        tk.Label(bp,textvariable=self.status,bg=PANEL,fg=MUTED,font=(FONT,13),anchor="w").pack(fill="x")
        self.bar=ttk.Progressbar(bp,variable=self.progress,maximum=100,style="Horizontal.TProgressbar");self.bar.pack(fill="x",pady=(10,12))
        br=tk.Frame(bp,bg=PANEL);br.pack(fill="x")
        self.download_btn=self.button(br,"Скачать",self.download,large=True);self.download_btn.pack(side="left")
        self.button(br,"Открыть папку",self.open_folder,True).pack(side="left",padx=10)
        self.button(br,"Проверить компоненты",self.startup_check,True).pack(side="right")
        tk.Label(self.footer,text=f"Загружайте материалы, на которые у вас есть права. • версия {VERSION}",bg=BG,fg=MUTED,font=(FONT,11)).pack(pady=(0,4))
    def clip_panel(self,cp):
        tk.Label(cp,text="ФРАГМЕНТ (необязательно)",font=(FONT,12,"bold"),fg=MUTED,bg=PANEL).pack(anchor="w")
        row=tk.Frame(cp,bg=PANEL);row.pack(fill="x",pady=(8,0))
        for label,var in (("С",self.start),("По",self.end)):
            tk.Label(row,text=label,bg=PANEL,fg=MUTED,font=(FONT,13)).pack(side="left",padx=(0,8))
            tk.Entry(row,textvariable=var,width=10,bg=PANEL2,fg=TEXT,insertbackground=TEXT,relief="flat",highlightthickness=2,highlightbackground=TEXT,highlightcolor=TEXT,font=(FONT,14),justify="center").pack(side="left",ipady=6,padx=(0,18))
        tk.Label(row,text="Например 1:30 и 2:45. Пусто — всё видео.",bg=PANEL,fg=MUTED,font=(FONT,12)).pack(side="left")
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
    def startup_check(self):
        self.status.set("Проверяю компоненты и обновления…")
        threading.Thread(target=self.check_worker,daemon=True).start()
    def check_worker(self):
        rows=[]
        try:
            latest=get_latest_yt_dlp()
        except Exception as e:latest=None; neterr=str(e)
        current=yt_dlp_version()
        if not current: rows.append(("yt-dlp","Не установлен",True))
        elif latest and current!=latest: rows.append(("yt-dlp",f"{current} → {latest}",True))
        else: rows.append(("yt-dlp",current+" (актуален)" if latest else current+" (версия не проверена)",False))
        ff=ffmpeg_version()
        if not ff: rows.append(("FFmpeg","Не установлен",True))
        else:
            rows.append(("FFmpeg",ff+" (локальная проверка)",False))
        deno=DENO_EXE.exists() or shutil.which("deno")
        rows.append(("Deno (нужен для YouTube)","Установлен" if deno else "Не установлен",not deno))
        self.root.after(0,lambda:self.show_components(rows))
    def show_components(self,rows):
        missing=[r for r in rows if r[2]]
        win=tk.Toplevel(self.root);win.title("Проверка компонентов — Sodr");win.resizable(False,False);win.configure(bg=BG);win.transient(self.root);win.grab_set()
        tk.Label(win,text="Компоненты Sodr",font=(FONT,21,"bold"),fg=TEXT,bg=BG).pack(anchor="w",padx=20,pady=(20,8))
        tk.Label(win,text="Проверка завершена. При необходимости можно установить или обновить.",font=(FONT,12),fg=MUTED,bg=BG,wraplength=470,justify="left").pack(anchor="w",padx=20)
        listbox=tk.Frame(win,bg=PANEL,padx=14,pady=12);listbox.pack(fill="x",padx=20,pady=15)
        for name,version,need in rows:
            line=tk.Frame(listbox,bg=PANEL);line.pack(fill="x",pady=4)
            tk.Label(line,text=name,font=(FONT,13,"bold"),fg=TEXT,bg=PANEL).pack(side="left")
            tk.Label(line,text=version,fg=TEXT if need else MUTED,bg=PANEL,font=(FONT,12)).pack(side="right")
        actions=tk.Frame(win,bg=BG);actions.pack(fill="x",padx=20,pady=5)
        if missing:
            self.button(actions,"Установить / обновить",lambda:self.run_updates(win,missing),large=True).pack(side="left")
        else:
            tk.Label(actions,text="Всё необходимое установлено.",fg=TEXT,bg=BG,font=(FONT,13,"bold")).pack(side="left")
        self.button(actions,"Закрыть",win.destroy,True).pack(side="right")
        self.status.set("Проверка компонентов завершена.")
    def run_updates(self,win,items):
        win.destroy()
        update=tk.Toplevel(self.root);update.title("Установка компонентов — Sodr");update.minsize(int(500*self.k),int(280*self.k));update.configure(bg=BG);update.transient(self.root);update.grab_set()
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
    def fetch_info(self):
        url=self.url.get().strip()
        if not url:messagebox.showwarning("Нет ссылки","Вставьте ссылку на видео.");return
        exe=str(YT_DLP_EXE) if YT_DLP_EXE.exists() else shutil.which("yt-dlp")
        if not exe:messagebox.showerror("yt-dlp отсутствует","Откройте «Проверить компоненты» и установите yt-dlp.");return
        self.status.set("Получаю информацию…");self.download_btn.configure(state="disabled")
        threading.Thread(target=self.fetch_worker,args=(url,exe),daemon=True).start()
    def fetch_worker(self,url,exe):
        try:
            cmd=[exe,"--encoding","utf-8","-J","--no-warnings","--skip-download",url]
            r=run_command(cmd)
            if not r or r.returncode!=0:raise RuntimeError((r.stderr if r else "Не удалось запустить yt-dlp"))
            info=json.loads(r.stdout);self.info=info
            dur=info.get("duration");duration=f"{int(dur//60)}:{int(dur%60):02d}" if dur else "—"
            count=sum(1 for f in info.get("formats",[]) if f.get("height"))
            self.root.after(0,lambda:self.details.configure(text=f"{info.get('title','Без названия')}\nДлительность: {duration} • Видео-потоков: {count}",fg=TEXT))
            self.root.after(0,lambda:self.status.set("Информация получена. Можно скачивать."))
        except Exception as e:self.root.after(0,lambda:messagebox.showerror("Ошибка получения информации",str(e)))
        finally:self.root.after(0,lambda:self.download_btn.configure(state="normal"))
    def download(self):
        if self.busy: messagebox.showinfo("Sodr","Подождите: идёт установка или обновление.");return
        if not self.info:messagebox.showinfo("Сначала информация","Сначала нажмите «Получить информацию».");return
        dest=self.destination.get().strip()
        if not dest:messagebox.showwarning("Папка не выбрана","Выберите папку.");return
        try:
            start,end=parse_time(self.start.get()),parse_time(self.end.get())
            dur=self.info.get("duration")
            if end is not None and end<=(start or 0): raise ValueError("Конец фрагмента должен быть позже начала.")
            if dur and start is not None and start>=dur: raise ValueError("Начало фрагмента позже конца видео.")
        except ValueError as e: messagebox.showwarning("Фрагмент",str(e));return
        clip=None if start is None and end is None else (start or 0,end)
        if clip and not (FFMPEG_EXE.exists() or shutil.which("ffmpeg")):
            messagebox.showwarning("Нужен FFmpeg","Для фрагмента установите FFmpeg («Проверить компоненты»).");return
        os.makedirs(dest,exist_ok=True);self.download_btn.configure(state="disabled");self.progress.set(0);self.busy=True
        if clip: self.bar.configure(mode="indeterminate");self.bar.start(12)
        threading.Thread(target=self.download_worker,args=(dest,clip),daemon=True).start()
    def stop_bar(self):
        self.bar.stop();self.bar.configure(mode="determinate");self.busy=False
        self.download_btn.configure(state="normal")
    def download_worker(self,dest,clip=None):
        exe=str(YT_DLP_EXE) if YT_DLP_EXE.exists() else shutil.which("yt-dlp")
        mode=self.mode.get();fmt=self.format_choice.get();quality=self.quality.get()
        args=[exe,"--newline","--no-warnings","--encoding","utf-8","-o",os.path.join(dest,"%(title)s.%(ext)s")]
        if mode=="Только аудио":
            args+=["-f","bestaudio/best","-x","--audio-format",fmt.lower()]
        else:
            height={"2160p (4K)":2160,"1440p":1440,"1080p":1080,"720p":720,"480p":480,"360p":360}.get(quality)
            limit=f"[height<={height}]" if height else ""
            selector=f"bestvideo{limit}+bestaudio/best{limit}/best"
            if fmt=="WebM": selector=f"bestvideo[ext=webm]{limit}+bestaudio[ext=webm]/best[ext=webm]{limit}"
            args+=["-f",selector,"--merge-output-format",fmt.lower()]
        if FFMPEG_EXE.exists(): args+=["--ffmpeg-location",str(FFMPEG_EXE.parent)]
        if clip:
            a,b=clip
            tag=f"{int(a)}-{int(b) if b is not None else 'end'}"
            args[args.index("-o")+1]=os.path.join(dest,f"%(title)s [{tag}].%(ext)s")
            args+=["--download-sections",f"*{a}-{b if b is not None else 'inf'}","--force-keyframes-at-cuts"]
        args+=[self.url.get().strip()]
        try:
            self.root.after(0,lambda:self.status.set("Вырезаю фрагмент…" if clip else "Загрузка запущена…"))
            errors=[]
            proc=subprocess.Popen(args,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding="utf-8",errors="replace",creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
            for line in proc.stdout:
                if line.startswith("ERROR"): errors.append(line.strip())
                m=re.search(r"(\d+(?:\.\d+)?)%",line)
                if m and not clip:
                    pct=float(m.group(1));self.root.after(0,lambda p=pct:self.progress.set(p));self.root.after(0,lambda p=pct:self.status.set(f"Загрузка: {p:.1f}%"))
            code=proc.wait()
            if code:raise RuntimeError("\n".join(errors[-3:])[:900] or f"yt-dlp завершился с кодом {code}.")
            self.root.after(0,lambda:self.progress.set(100));self.root.after(0,lambda:self.status.set("Готово. Файл сохранён."))
        except Exception as e:
            text=str(e)
            self.root.after(0,lambda:(self.status.set("Ошибка загрузки."),messagebox.showerror("Ошибка загрузки",text)))
        finally:self.root.after(0,self.stop_bar)
    def check_app_update(self):
        def worker():
            try:
                found=find_update()
                if not found: return
                tag,asset=found
                while self.busy: time.sleep(1)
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
    load_font()
    root=tk.Tk();Sodr(root);root.mainloop()
