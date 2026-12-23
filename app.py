"""IPA Manager Windows desktop UI."""
import tkinter as tk
from tkinter import ttk, messagebox, filedialog, simpledialog
from pathlib import Path
import os
import queue
import threading
import shutil
from core import Engine, EngineError, VERSION, ENGINE_VERSION, LIBRARY, inspect_ipa, engine_path

BG='#101827'; PANEL='#172438'; TEXT='#eaf0f8'; MUTED='#97aac2'; ACCENT='#427ad6'

class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title('IPA Manager • '+VERSION)
        self.geometry('1090x690'); self.minsize(840,550); self.configure(bg=BG)
        self.engine=Engine(); self.busy=False; self.events=queue.Queue(); self.controls=[]
        self.style=ttk.Style(self); self.style.theme_use('clam')
        self.style.configure('.', font=('Segoe UI',10), background=BG, foreground=TEXT)
        self.style.configure('TFrame',background=BG); self.style.configure('TLabel',background=BG,foreground=TEXT)
        self.style.configure('TButton',background=PANEL,foreground=TEXT,padding=(12,8),borderwidth=0)
        self.style.map('TButton',background=[('active',ACCENT),('disabled',BG)],foreground=[('disabled',MUTED)])
        self.style.configure('TEntry',fieldbackground=PANEL,foreground=TEXT,insertcolor=TEXT,padding=7)
        self.style.configure('Treeview',background=PANEL,fieldbackground=PANEL,foreground=TEXT,rowheight=30,borderwidth=0)
        self.style.configure('Treeview.Heading',background=BG,foreground=MUTED,padding=7)
        self.style.map('Treeview',background=[('selected',ACCENT)],foreground=[('selected','#ffffff')])
        self.style.configure('TNotebook',background=BG,borderwidth=0); self.style.configure('TNotebook.Tab',padding=(16,9),background=PANEL,foreground=TEXT)
        self.style.map('TNotebook.Tab',background=[('selected',ACCENT)])
        self.style.configure('TProgressbar',background=ACCENT,troughcolor=PANEL)
        header=ttk.Frame(self,padding=(22,18)); header.pack(fill='x')
        ttk.Label(header,text='IPA Manager',font=('Segoe UI',24,'bold')).pack(side='left')
        self.account=tk.StringVar(value='Вход не проверен'); ttk.Label(header,textvariable=self.account,foreground=MUTED).pack(side='right')
        self.tabs=ttk.Notebook(self); self.tabs.pack(fill='both',expand=True,padx=22,pady=(0,12))
        self.account_tab=ttk.Frame(self.tabs,padding=24); self.apps_tab=ttk.Frame(self.tabs,padding=16); self.library_tab=ttk.Frame(self.tabs,padding=16); self.diag_tab=ttk.Frame(self.tabs,padding=20)
        for frame,name in [(self.account_tab,'Аккаунт Apple'),(self.apps_tab,'Приложения'),(self.library_tab,'Библиотека IPA'),(self.diag_tab,'Диагностика')]: self.tabs.add(frame,text=name)
        self.build_account(); self.build_apps(); self.build_library(); self.build_diag()
        foot=ttk.Frame(self,padding=(22,0,22,14)); foot.pack(fill='x')
        self.status=tk.StringVar(value='Готово'); ttk.Label(foot,textvariable=self.status).pack(side='left')
        self.progress=ttk.Progressbar(foot,mode='indeterminate',length=130); self.progress.pack(side='right',padx=8)
        self.cancel=ttk.Button(foot,text='Отмена',command=self.engine.cancel,state='disabled'); self.cancel.pack(side='right')
        self.after(100,self.poll); self.refresh_library(); self.protocol('WM_DELETE_WINDOW',self.close)
    def btn(self,parent,text,fn,pack=True,**kwargs):
        b=ttk.Button(parent,text=text,command=fn); self.controls.append(b)
        if pack: b.pack(side='left',padx=(0,8),**kwargs)
        return b
    def build_account(self):
        f=self.account_tab
        ttk.Label(f,text='Вход в Apple Account',font=('Segoe UI',18,'bold')).pack(anchor='w',pady=(0,12))
        ttk.Label(f,text='Используйте аккаунт, на котором приобретены приложения. Пароль и код не сохраняются интерфейсом.',wraplength=720,foreground=MUTED).pack(anchor='w',pady=(0,20))
        ttk.Label(f,text='Apple ID (email или телефон)').pack(anchor='w'); self.email=ttk.Entry(f,width=50); self.email.pack(anchor='w',pady=(4,14))
        ttk.Label(f,text='Пароль').pack(anchor='w'); self.password=ttk.Entry(f,width=50,show='•'); self.password.pack(anchor='w',pady=(4,18))
        bar=ttk.Frame(f); bar.pack(anchor='w'); self.btn(bar,'Войти',self.login); self.btn(bar,'Проверить сессию',self.info); self.btn(bar,'Выйти',self.logout)
        ttk.Label(f,text='Код двухфакторной аутентификации запрашивается отдельно.\nПрограмма не изменяет регион телефона или аккаунта.',foreground=MUTED,justify='left').pack(anchor='w',pady=24)
    def build_apps(self):
        f=self.apps_tab; bar=ttk.Frame(f); bar.pack(fill='x',pady=(0,10))
        self.query=ttk.Entry(bar,width=35); self.query.pack(side='left',padx=(0,8)); self.query.bind('<Return>',lambda e:self.search())
        self.btn(bar,'Поиск',self.search); self.btn(bar,'Мои покупки',lambda:self.task('Получение покупок',lambda:self.engine.apps(),self.show_apps))
        self.tree=self.table(f,('id','name','bundle','ver'),('App Store ID','Название','Bundle ID','Версия'),(115,280,260,90))
        self.tree.bind('<<TreeviewSelect>>',self.select_app)
        b=ttk.Frame(f); b.pack(fill='x',pady=10); ttk.Label(b,text='App ID:').pack(side='left'); self.app_id=ttk.Entry(b,width=19); self.app_id.pack(side='left',padx=6)
        self.btn(b,'Версии',self.versions); self.btn(b,'Скачать IPA',self.download)
        ttk.Label(f,text='Можно указать App Store ID вручную, в том числе для ранее приобретённого приложения, отсутствующего в поиске.',foreground=MUTED,wraplength=850).pack(anchor='w')
    def table(self,parent,cols,headers,widths):
        wrap=ttk.Frame(parent); wrap.pack(fill='both',expand=True); tree=ttk.Treeview(wrap,columns=cols,show='headings',selectmode='browse'); scroll=ttk.Scrollbar(wrap,orient='vertical',command=tree.yview); tree.configure(yscrollcommand=scroll.set)
        for c,h,w in zip(cols,headers,widths): tree.heading(c,text=h); tree.column(c,width=w,minwidth=65)
        tree.pack(side='left',fill='both',expand=True); scroll.pack(side='right',fill='y'); return tree
    def build_library(self):
        f=self.library_tab; b=ttk.Frame(f); b.pack(fill='x',pady=(0,10)); self.btn(b,'Обновить',self.refresh_library); self.btn(b,'Импорт IPA',self.import_ipa); self.btn(b,'Экспорт IPA',self.export_ipa); self.btn(b,'Открыть папку',lambda:os.startfile(LIBRARY))
        self.local=self.table(f,('name','bundle','ver','size','path'),('Название','Bundle ID','Версия','МБ','Файл'),(190,210,90,70,280))
        ttk.Label(f,text='Файлы остаются на компьютере. Перенос IPA не переносит данные приложения или лицензию на другой Apple Account.',foreground=MUTED,wraplength=850).pack(anchor='w',pady=10)
    def build_diag(self):
        f=self.diag_tab; ttk.Label(f,text='Диагностика',font=('Segoe UI',18,'bold')).pack(anchor='w',pady=(0,12))
        ttk.Label(f,text=f'Интерфейс {VERSION}  •  Целевое ядро IPATool {ENGINE_VERSION}\nЯдро: '+('найдено' if engine_path().is_file() else 'не найдено'),justify='left').pack(anchor='w',pady=10)
        self.btn(f,'Проверить сессию',self.info,pack=False).pack(anchor='w',pady=5)
        ttk.Label(f,text='−29004: ошибка инициализации аутентификации. Смена региона iPhone не является подтверждённым решением. Проверьте доступность Apple Account, подключение к сети и актуальность ядра.',wraplength=760,foreground=MUTED,justify='left').pack(anchor='w',pady=10)
        self.diag=tk.Text(f,height=9,bg=PANEL,fg=TEXT,insertbackground=TEXT,relief='flat',wrap='word'); self.diag.pack(fill='both',expand=True,pady=8); self.diag.configure(state='disabled')
        self.btn(f,'Очистить журнал',self.clear_log,pack=False).pack(anchor='w')
    def log(self,msg):
        self.diag.configure(state='normal'); self.diag.insert('end',msg+'\n'); self.diag.see('end'); self.diag.configure(state='disabled')
    def clear_log(self): self.diag.configure(state='normal'); self.diag.delete('1.0','end'); self.diag.configure(state='disabled')
    def task(self, label, fn, done):
        if self.busy: return
        self.busy=True; self.status.set(label+'…'); self.progress.start(12); self.cancel.configure(state='normal')
        for b in self.controls:b.configure(state='disabled')
        def run():
            try:self.events.put((done,fn(),None))
            except Exception as exc:self.events.put((done,None,str(exc) if isinstance(exc,EngineError) else 'Локальная ошибка: '+type(exc).__name__))
        threading.Thread(target=run,daemon=True).start()
    def poll(self):
        try:
            done,value,err=self.events.get_nowait(); self.busy=False; self.progress.stop(); self.cancel.configure(state='disabled')
            for b in self.controls:b.configure(state='normal')
            if err:self.status.set('Ошибка'); self.log(err); messagebox.showerror('IPA Manager',err,parent=self)
            else:
                self.status.set('Готово')
                try:done(value)
                except Exception as exc: messagebox.showerror('IPA Manager','Ошибка интерфейса: '+type(exc).__name__,parent=self)
        except queue.Empty:pass
        self.after(100,self.poll)
    def login(self):
        email=self.email.get().strip(); password=self.password.get(); self.password.delete(0,'end')
        if not email or not password:return messagebox.showwarning('Вход','Введите Apple ID и пароль.',parent=self)
        def finished(result):
            if result=='2fa':
                code=simpledialog.askstring('Двухфакторная аутентификация','Введите шестизначный код Apple:',parent=self)
                if code and len(code.strip())==6 and code.strip().isdigit():
                    self.task('Подтверждение входа',lambda:self.engine.login(email,password,code.strip()),second)
            else:self.logged_in()
        def second(result):
            if result=='ok':self.logged_in()
            else:messagebox.showwarning('Вход','Apple снова запросила код. Начните вход заново.',parent=self)
        self.task('Авторизация',lambda:self.engine.login(email,password),finished)
    def logged_in(self):self.account.set('Apple Account: вход выполнен'); self.log('Авторизация подтверждена.'); self.tabs.select(self.apps_tab)
    def info(self):
        def finish(rows):
            if not any(r.get('success') is True for r in rows):raise EngineError('Нет подтверждения сессии')
            self.account.set('Apple Account: сессия найдена'); self.log('Ядро подтвердило наличие сохранённой сессии.')
        self.task('Проверка сессии',lambda:self.engine.run(['auth','info']),finish)
    def logout(self):
        if messagebox.askyesno('Выход','Удалить сохранённую сессию IPATool?',parent=self):self.task('Выход',lambda:self.engine.run(['auth','revoke']),lambda _:self.account.set('Apple Account: выход выполнен'))
    def search(self):
        term=self.query.get().strip()
        if term:self.task('Поиск в App Store',lambda:self.engine.apps(term),self.show_apps)
    def show_apps(self,rows):
        self.tree.delete(*self.tree.get_children())
        for row in rows:self.tree.insert('','end',values=row)
        self.status.set(f'Приложений: {len(rows)}')
    def select_app(self,event=None):
        selected=self.tree.selection()
        if selected:self.app_id.delete(0,'end'); self.app_id.insert(0,str(self.tree.item(selected[0],'values')[0]))
    def versions(self):
        ident=self.app_id.get().strip()
        def finish(versions):
            window=tk.Toplevel(self,bg=BG); window.title('Доступные версии • '+ident); window.geometry('400x450'); ttk.Label(window,text='Идентификаторы версий Apple').pack(pady=10)
            lb=tk.Listbox(window,bg=PANEL,fg=TEXT,selectbackground=ACCENT); lb.pack(fill='both',expand=True,padx=15,pady=5)
            for v in versions:lb.insert('end',v)
            def take():
                sel=lb.curselection()
                if sel:version=lb.get(sel[0]); window.destroy(); self.download(version=version)
            ttk.Button(window,text='Скачать выбранную версию',command=take).pack(pady=10)
        self.task('Получение версий',lambda:self.engine.versions(ident),finish)
    def download(self,version=''):
        ident=self.app_id.get().strip()
        if not ident.isdigit():return messagebox.showwarning('Загрузка','Выберите приложение или введите App Store ID.',parent=self)
        LIBRARY.mkdir(parents=True,exist_ok=True)
        name=ident+('-'+version if version else '')+'.ipa'; path=filedialog.asksaveasfilename(parent=self,initialdir=LIBRARY,initialfile=name,defaultextension='.ipa',filetypes=[('IPA','*.ipa')])
        if path:self.task('Загрузка IPA',lambda:self.engine.download(ident,path,version),lambda _: (self.refresh_library(),self.log('IPA сохранён и метаданные прочитаны.')))
    def refresh_library(self):
        LIBRARY.mkdir(parents=True,exist_ok=True); self.local.delete(*self.local.get_children())
        for p in sorted(LIBRARY.glob('*.ipa')):
            try:
                name,bundle,ver,size,path=inspect_ipa(p); self.local.insert('','end',values=(name,bundle,ver,round(size/1048576,2),path))
            except EngineError:self.local.insert('','end',values=(p.stem,'Не прочитан','','',str(p)))
    def import_ipa(self):
        paths=filedialog.askopenfilenames(parent=self,filetypes=[('IPA','*.ipa')]); n=0
        for src in paths:
            p=Path(src); dest=LIBRARY/p.name
            try:
                inspect_ipa(p)
                if dest.exists():continue
                shutil.copy2(p,dest); n+=1
            except (EngineError,OSError):continue
        self.refresh_library(); self.status.set(f'Импортировано: {n} из {len(paths)}')
    def export_ipa(self):
        selected=self.local.selection()
        if not selected:return messagebox.showinfo('Экспорт','Выберите IPA в библиотеке.',parent=self)
        src=Path(self.local.item(selected[0],'values')[-1]); dest=filedialog.asksaveasfilename(parent=self,initialfile=src.name,defaultextension='.ipa',filetypes=[('IPA','*.ipa')])
        if dest:
            try:shutil.copy2(src,dest); self.status.set('IPA экспортирован')
            except OSError:messagebox.showerror('Экспорт','Не удалось скопировать файл.',parent=self)
    def close(self):
        if self.busy and not messagebox.askyesno('Выход','Прервать текущую операцию?',parent=self):return
        self.engine.cancel(); self.destroy()

if __name__=='__main__':App().mainloop()
