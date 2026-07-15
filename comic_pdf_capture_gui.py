from __future__ import annotations

import json, shutil, sys, threading, time
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from PIL import Image
from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeoutError


def base_dir() -> Path:
    return Path(sys.executable).resolve().parent if getattr(sys, 'frozen', False) else Path(__file__).resolve().parent


def tesseract_path() -> str | None:
    for p in [base_dir()/"tesseract"/"tesseract.exe", Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe")]:
        if p.exists():
            return str(p)
    return shutil.which("tesseract")


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("漫画截图、OCR 与 PDF")
        self.geometry("730x560")
        self.resizable(False, False)
        self.url = tk.StringVar(value="https://weread.qq.com/")
        self.out = tk.StringVar(value=str(Path.home()/"Desktop"/"ComicOutput"))
        self.wait = tk.StringVar(value="1.2")
        self.max_pages = tk.StringVar(value="1000")
        self.min_area = tk.StringVar(value="120000")
        self.status = tk.StringVar(value="等待开始")
        self.go = threading.Event()

        fields = [
            ("阅读页网址", self.url), ("输出文件夹", self.out),
            ("翻页等待（秒）", self.wait), ("最大跨页数", self.max_pages),
            ("图片最小面积", self.min_area),
        ]
        for i,(lab,var) in enumerate(fields):
            ttk.Label(self,text=lab).grid(row=i,column=0,sticky="w",padx=12,pady=7)
            ttk.Entry(self,textvariable=var,width=62 if i<2 else 18).grid(row=i,column=1,sticky="w",padx=12,pady=7)
        ttk.Button(self,text="选择",command=self.pick).grid(row=1,column=2,padx=8)
        self.open_btn=ttk.Button(self,text="打开 Edge",command=self.start)
        self.open_btn.grid(row=5,column=0,columnspan=3,pady=15)
        self.go_btn=ttk.Button(self,text="已登录并进入正文第一页，开始",command=self.signal,state="disabled")
        self.go_btn.grid(row=6,column=0,columnspan=3,pady=5)
        ttk.Separator(self).grid(row=7,column=0,columnspan=3,sticky="ew",padx=12,pady=12)
        ttk.Label(self,justify="left",text=(
            "流程：识别当前左右大图 → 从左到右点击 → 截取放大图 → 中文 OCR → 关闭放大图 → 下一页。\n"
            "输出 screenshots.pdf、ocr_text.txt 和 pages 图片文件夹。\n\n"
            "仅用于你拥有且平台允许离线保存的内容。网站结构变化时，可能需要调整图片最小面积。"
        )).grid(row=8,column=0,columnspan=3,sticky="w",padx=18,pady=6)
        ttk.Label(self,textvariable=self.status,wraplength=680).grid(row=9,column=0,columnspan=3,sticky="w",padx=18,pady=14)

    def pick(self):
        p=filedialog.askdirectory(initialdir=self.out.get())
        if p:self.out.set(p)

    def signal(self):
        self.go.set(); self.go_btn.config(state="disabled"); self.status.set("处理中，请不要操作浏览器。")

    def set_status(self,s): self.after(0,lambda:self.status.set(s))
    def done(self,ok,s):
        def f():
            self.open_btn.config(state="normal"); self.go_btn.config(state="disabled"); self.status.set(s)
            (messagebox.showinfo if ok else messagebox.showerror)("完成" if ok else "失败",s)
        self.after(0,f)

    def start(self):
        try:
            wait=float(self.wait.get()); max_pages=int(self.max_pages.get()); min_area=int(self.min_area.get())
        except ValueError:
            messagebox.showerror("参数错误","等待时间、最大跨页数或图片面积格式错误。") ; return
        tess=tesseract_path()
        if not tess:
            messagebox.showerror("缺少 OCR 引擎","请使用完整便携包，并让 tesseract 文件夹与 EXE 同目录。") ; return
        pytesseract.pytesseract.tesseract_cmd=tess
        self.open_btn.config(state="disabled"); self.go_btn.config(state="normal")
        threading.Thread(target=self.worker,args=(self.url.get(),Path(self.out.get()),wait,max_pages,min_area),daemon=True).start()

    @staticmethod
    def candidates(page,min_area):
        return page.evaluate(f"""() => {{
          const out=[]; const seen=new Set();
          for (const el of document.querySelectorAll('img,canvas,svg,[role="img"]')) {{
            const r=el.getBoundingClientRect(), s=getComputedStyle(el);
            if(r.width<180||r.height<220||r.width*r.height<{min_area}) continue;
            if(r.bottom<80||r.top>innerHeight-40||s.display==='none'||s.visibility==='hidden'||Number(s.opacity)<.15) continue;
            const k=[Math.round(r.left),Math.round(r.top),Math.round(r.width),Math.round(r.height)].join(',');
            if(seen.has(k)) continue; seen.add(k);
            out.push({{x:r.left+r.width/2,y:r.top+r.height/2,left:r.left,top:r.top,width:r.width,height:r.height}});
          }}
          out.sort((a,b)=>a.left-b.left||a.top-b.top); return out.slice(0,4);
        }}""")

    @staticmethod
    def largest(page):
        return page.evaluate("""() => {
          let best=null;
          for(const el of document.querySelectorAll('img,canvas,svg,[role="img"]')){
            const r=el.getBoundingClientRect(),s=getComputedStyle(el);
            if(r.width<250||r.height<300||r.bottom<=0||r.top>=innerHeight||s.display==='none'||s.visibility==='hidden')continue;
            const area=Math.max(0,Math.min(r.right,innerWidth)-Math.max(r.left,0))*Math.max(0,Math.min(r.bottom,innerHeight)-Math.max(r.top,0));
            if(!best||area>best.area)best={left:r.left,top:r.top,width:r.width,height:r.height,area};
          } return best;
        }""")

    @staticmethod
    def ocr(path):
        with Image.open(path) as im:
            return pytesseract.image_to_string(ImageOps.autocontrast(im.convert('L')),lang='chi_sim+eng',config='--psm 6').strip()

    @staticmethod
    def pdf(paths,out):
        ims=[Image.open(p).convert('RGB') for p in paths]
        try:
            if not ims: raise RuntimeError('没有截取到图片')
            ims[0].save(out,'PDF',save_all=True,append_images=ims[1:],resolution=150)
        finally:
            for im in ims: im.close()

    def worker(self,url,out_dir,wait,max_pages,min_area):
        try:
            out_dir.mkdir(parents=True,exist_ok=True); pages=out_dir/'pages'; pages.mkdir(exist_ok=True)
            for p in pages.glob('*.png'): p.unlink(missing_ok=True)
            images=[]; texts=[]; seq=1
            with sync_playwright() as p:
                browser=p.chromium.launch(channel='msedge',headless=False,args=['--start-maximized'])
                ctx=browser.new_context(viewport={'width':1740,'height':862},device_scale_factor=1)
                page=ctx.new_page(); page.goto(url,wait_until='domcontentloaded')
                self.go.clear(); self.go.wait()
                for spread in range(1,max_pages+1):
                    time.sleep(wait); cs=self.candidates(page,min_area)
                    if not cs: raise RuntimeError(f'第 {spread} 跨页没有识别到图片，请把“图片最小面积”调小后重试。')
                    for i,c in enumerate(cs,1):
                        self.set_status(f'第 {spread} 跨页，第 {i}/{len(cs)} 张')
                        page.mouse.click(c['x'],c['y']); time.sleep(.8)
                        r=self.largest(page); shot=pages/f'{seq:04d}.png'
                        if r:
                            x=max(0,r['left']); y=max(0,r['top']); w=min(r['width'],1740-x); h=min(r['height'],862-y)
                            page.screenshot(path=str(shot),clip={'x':x,'y':y,'width':w,'height':h})
                        else: page.screenshot(path=str(shot),full_page=False)
                        images.append(shot); texts.append(f'===== 第 {seq} 张 =====\n{self.ocr(shot)}\n'); seq+=1
                        # 关闭放大图：有些阅读器不响应 Escape，需要点击图片外的黑色遮罩。
                        page.keyboard.press('Escape')
                        time.sleep(.25)

                        viewport = page.viewport_size or {'width': 1740, 'height': 862}
                        close_points = [
                            (50, viewport['height'] / 2),
                            (viewport['width'] - 50, viewport['height'] / 2),
                            (viewport['width'] / 2, 35),
                        ]
                        for cx, cy in close_points:
                            try:
                                page.mouse.click(cx, cy)
                                time.sleep(.3)
                                test_next = page.get_by_text('下一页', exact=True).last
                                if test_next.count() and test_next.is_visible():
                                    break
                            except Exception:
                                pass

                    nxt=page.get_by_text('下一页',exact=True).last
                    if nxt.count()==0 or not nxt.is_visible(): break
                    cls=(nxt.get_attribute('class') or '').lower()
                    if 'disabled' in cls or nxt.get_attribute('aria-disabled')=='true' or nxt.get_attribute('disabled') is not None: break
                    try: nxt.click(timeout=5000)
                    except PlaywrightTimeoutError: break
                    time.sleep(wait)
                browser.close()
            self.pdf(images,out_dir/'screenshots.pdf')
            (out_dir/'ocr_text.txt').write_text('\n'.join(texts),encoding='utf-8-sig')
            self.done(True,f'完成，共 {len(images)} 张。\n{out_dir}')
        except Exception as e: self.done(False,f'运行失败：{e}')

if __name__=='__main__': App().mainloop()
