#!/usr/bin/env python3
"""Project Capsule v0.9 — offline ZIP, metadata and reviewed AI knowledge (Tkinter)."""
from __future__ import annotations
import queue
import threading
from pathlib import Path
import webbrowser
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog

from importer import ImportRejected, preview, commit
from new_project import create
from handoff import build_package, export as export_ai
from metadata import preview as metadata_preview, commit as metadata_commit
from context import preview as context_preview, apply as context_apply
from knowledge import proposal as knowledge_proposal, apply as knowledge_apply
from intelligence import proposal as intelligence_proposal, apply as intelligence_apply
import json


class CapsuleWizard:
    def __init__(self, root: tk.Tk):
        self.root = root
        root.title('Project Capsule — управление архивом')
        root.geometry('980x700')
        root.minsize(720, 550)
        root.configure(background='#101827')
        self.events = queue.Queue()
        self.plan = None
        self.busy = False
        self.project = tk.StringVar()
        self.archive = tk.StringVar()
        self.title = tk.StringVar()
        self.collection = tk.StringVar(value='imports')
        self.keep_source = tk.BooleanVar(value=False)
        self.status = tk.StringVar(value='Выберите проект и ZIP. Анализ не изменяет файлы.')
        style = ttk.Style()
        style.theme_use('clam')
        style.configure('.', font=('Segoe UI', 10), background='#101827', foreground='#e7efff')
        style.configure('TFrame', background='#101827')
        style.configure('TLabel', background='#101827', foreground='#d9e4f6')
        style.configure('Hint.TLabel', foreground='#94a6c4')
        style.configure('TEntry', fieldbackground='#192437', foreground='#eaf2ff', bordercolor='#465672', padding=8)
        style.configure('TButton', background='#263a55', foreground='#f0f5ff', padding=(12, 9))
        style.map('TButton', background=[('active','#365073'),('disabled','#1d2839')], foreground=[('disabled','#738399')])
        style.configure('Accent.TButton', background='#3c7779', foreground='#fff', padding=(18, 10))
        style.map('Accent.TButton', background=[('active','#459093'),('disabled','#1d2839')])
        style.configure('Treeview', background='#182337', fieldbackground='#182337', foreground='#dce7f8', rowheight=31, borderwidth=0)
        style.configure('Treeview.Heading', background='#2a3b54', foreground='#eaf2ff', font=('Segoe UI', 9, 'bold'))
        style.map('Treeview', background=[('selected','#3e5776')])
        style.configure('TProgressbar', troughcolor='#223047', background='#6fd4c5')
        style.configure('TNotebook', background='#101827', bordercolor='#30465f')
        style.configure('TNotebook.Tab', background='#1e2c41', foreground='#b8cee5', padding=(14, 9), bordercolor='#2a3d56')
        style.map('TNotebook.Tab', background=[('selected','#385e66'),('active','#334a65')], foreground=[('selected','#ffffff'),('active','#ffffff')])
        style.configure('TCombobox', fieldbackground='#263a55', background='#263a55', foreground='#eef6ff', arrowcolor='#eef6ff', padding=7)
        style.map('TCombobox', fieldbackground=[('readonly','#263a55')], foreground=[('readonly','#eef6ff')], selectforeground=[('readonly','#eef6ff')], selectbackground=[('readonly','#263a55')])
        root.option_add('*TCombobox*Listbox.background', '#1b2638')
        root.option_add('*TCombobox*Listbox.foreground', '#eef6ff')
        body = ttk.Frame(root, padding=22)
        body.pack(fill='both', expand=True)
        ttk.Label(body, text='PROJECT CAPSULE', foreground='#76d6cc', font=('Segoe UI', 11, 'bold')).pack(anchor='w')
        ttk.Label(body, text='Файлы проекта и AI Capsule', font=('Segoe UI', 22, 'bold')).pack(anchor='w', pady=(1, 4))
        ttk.Label(body, text='Локально · ZIP импорт · компактный экспорт для любой LLM', style='Hint.TLabel').pack(anchor='w', pady=(0, 20))
        proj = ttk.Frame(body)
        proj.pack(fill='x', pady=(0, 12))
        ttk.Label(proj, text='Папка проекта', width=17).pack(side='left')
        ttk.Entry(proj, textvariable=self.project).pack(side='left', fill='x', expand=True, padx=7)
        ttk.Button(proj, text='Выбрать', command=self.pick_project).pack(side='left', padx=(0, 6))
        ttk.Button(proj, text='+ Новый', command=self.new_project).pack(side='left')
        az = ttk.Frame(body)
        az.pack(fill='x', pady=(0, 12))
        ttk.Label(az, text='Импортируемый ZIP', width=17).pack(side='left')
        ttk.Entry(az, textvariable=self.archive).pack(side='left', fill='x', expand=True, padx=7)
        ttk.Button(az, text='Выбрать ZIP', command=self.pick_archive).pack(side='left')
        extra = ttk.Frame(body)
        extra.pack(fill='x', pady=(0, 15))
        ttk.Label(extra, text='Название записи', width=17).pack(side='left')
        title_entry=ttk.Entry(extra, textvariable=self.title)
        title_entry.pack(side='left', fill='x', expand=True, padx=7)
        ttk.Label(extra, text='Раздел').pack(side='left', padx=(10, 7))
        self.collection_choice=ttk.Combobox(extra, textvariable=self.collection, values=['imports','builds','themes','docs','history'], width=13, state='readonly')
        self.collection_choice.pack(side='left')
        ttk.Checkbutton(body, text='Также сохранить исходный ZIP (занимает дополнительное место)', variable=self.keep_source, command=self.clear_plan).pack(anchor='w', pady=(0, 10))
        toolbar = ttk.Frame(body)
        toolbar.pack(fill='x', pady=(0, 11))
        self.scan_button = ttk.Button(toolbar, text='1  Анализировать ZIP', command=self.scan)
        self.scan_button.pack(side='left')
        self.commit_button = ttk.Button(toolbar, text='2  Импортировать в проект', command=self.start_commit, style='Accent.TButton', state='disabled')
        self.commit_button.pack(side='left', padx=9)
        ttk.Button(toolbar, text='Открыть каталог', command=self.open_catalog).pack(side='right')
        self.metadata_button = ttk.Button(toolbar, text='✎ Метаданные', command=self.open_metadata)
        self.metadata_button.pack(side='right', padx=(0, 9))
        self.export_button = ttk.Button(toolbar, text='Экспорт для ИИ', command=self.start_export)
        self.export_button.pack(side='right', padx=(0, 9))
        context_row = ttk.Frame(body)
        context_row.pack(fill='x', pady=(0, 7))
        ttk.Label(context_row, text='База знаний: факты из реестра → diff → подтверждение', style='Hint.TLabel').pack(side='left')
        self.context_button = ttk.Button(context_row, text='↻ Обновить контекст ИИ', command=self.start_context)
        self.context_button.pack(side='right')
        self.knowledge_button = ttk.Button(context_row, text='◆ Рассмотреть события', command=self.start_knowledge)
        self.knowledge_button.pack(side='right', padx=(0, 9))
        self.organize_button = ttk.Button(context_row, text='▦ Организовать файлы', command=self.start_organization)
        self.organize_button.pack(side='right', padx=(0, 9))
        self.progress = ttk.Progressbar(body, mode='determinate', maximum=100, value=0)
        self.progress.pack(fill='x', pady=(0, 11))
        ttk.Label(body, textvariable=self.status, style='Hint.TLabel', wraplength=900).pack(fill='x', pady=(0, 8))
        panel = ttk.Frame(body)
        panel.pack(fill='both', expand=True, pady=(6, 10))
        self.tree = ttk.Treeview(panel, show='headings', columns=('name','size','target'))
        for key, header, width in [('name','Файл в архиве',400), ('size','Размер',100), ('target','Папка назначения',275)]:
            self.tree.heading(key, text=header)
            self.tree.column(key, width=width, stretch=(key != 'size'))
        scroll = ttk.Scrollbar(panel, orient='vertical', command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side='left', fill='both', expand=True)
        scroll.pack(side='right', fill='y')
        ttk.Label(body, text='Безопасность: ZIP не запускается. Предпросмотр ничего не записывает. Импорт не назначает статус Stable/Accepted.', style='Hint.TLabel', wraplength=900).pack(anchor='w')
        self.project.trace_add('write', lambda *_: self.clear_plan())
        self.archive.trace_add('write', lambda *_: self.clear_plan())
        self.title.trace_add('write', lambda *_: self.clear_plan())
        self.collection.trace_add('write', lambda *_: self.clear_plan())
        root.after(120, self.poll)

    def clear_plan(self):
        self.plan=None
        self.commit_button.configure(state='disabled')

    def pick_project(self):
        folder=filedialog.askdirectory(title='Папка с capsule.json')
        if folder:
            self.project.set(folder)
            if not (Path(folder)/'capsule.json').is_file():
                messagebox.showwarning('Нет реестра', 'В этой папке нет capsule.json. Создайте новый Project Capsule.')

    def pick_archive(self):
        filename=filedialog.askopenfilename(title='ZIP для анализа', filetypes=[('ZIP-архивы','*.zip'),('Все файлы','*.*')])
        if filename:
            self.archive.set(filename)
            self.title.set(Path(filename).stem)

    def new_project(self):
        name=simpledialog.askstring('Новый Project Capsule', 'Название проекта:', parent=self.root)
        if not name:
            return
        folder=filedialog.askdirectory(title='Выберите новую или пустую папку')
        if not folder:
            return
        try:
            create(Path(folder),name)
        except (OSError,ValueError) as e:
            messagebox.showerror('Создание не удалось',str(e))
            return
        self.project.set(folder)
        self.status.set(f'Создан проект: {name}. Откройте INDEX.html или выберите ZIP.')

    def set_busy(self, value):
        self.busy=value
        self.scan_button.configure(state='disabled' if value else 'normal')
        self.export_button.configure(state='disabled' if value else 'normal')
        self.metadata_button.configure(state='disabled' if value else 'normal')
        self.context_button.configure(state='disabled' if value else 'normal')
        self.knowledge_button.configure(state='disabled' if value else 'normal')
        self.organize_button.configure(state='disabled' if value else 'normal')
        self.commit_button.configure(state='disabled' if value or not self.plan else 'normal')
        if value:
            self.progress.configure(mode='indeterminate')
            self.progress.start(13)
        else:
            self.progress.stop()
            self.progress.configure(mode='determinate', value=0)

    def run_worker(self, label, action):
        if self.busy:
            return
        self.set_busy(True)
        self.status.set(label)
        def work():
            try:
                self.events.put(('ok', action()))
            except Exception as e:
                self.events.put(('error', str(e)))
        threading.Thread(target=work, daemon=True).start()

    def scan(self):
        project=Path(self.project.get()).expanduser()
        archive=Path(self.archive.get()).expanduser()
        title=self.title.get().strip() or None
        col=self.collection.get()
        keep=self.keep_source.get()
        if not (project/'capsule.json').is_file():
            messagebox.showwarning('Выберите проект','Укажите папку проекта с capsule.json')
            return
        if not archive.is_file():
            messagebox.showwarning('Выберите ZIP','Укажите ZIP-архив')
            return
        self.run_worker('Чтение структуры и контрольной суммы ZIP. Исходные файлы не меняются…',
                        lambda: ('plan',preview(archive, project/'capsule.json', project, title, col, keep)))

    def start_commit(self):
        if self.busy or not self.plan:
            return
        plan=self.plan
        if not messagebox.askyesno('Подтвердить импорт',
                f'{plan["file_count"]} файлов, {plan["uncompressed_bytes"] / (1024**2):.1f} МБ распаковано.\n\n'
                f'Папка: {plan["target_dir"]}\nДополнительная копия ZIP: {"да" if plan.get("keep_source") else "нет"}\n\nБудут обновлены capsule.json и INDEX.html. Продолжить?', parent=self.root):
            return
        self.run_worker('Распаковка во временную папку, запись SHA-256 и перестройка INDEX.html…',
                        lambda: ('import',commit(plan)))

    def open_metadata(self):
        manifest = Path(self.project.get()).expanduser() / 'capsule.json'
        if not manifest.is_file():
            messagebox.showwarning('Сначала выберите проект', 'Нужна папка Capsule с capsule.json.')
            return
        try:
            MetadataEditor(self, manifest)
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            messagebox.showerror('Не удалось открыть редактор', str(exc))

    def start_organization(self):
        manifest = Path(self.project.get()).expanduser() / 'capsule.json'
        if not manifest.is_file():
            messagebox.showwarning('Нет проекта', 'Выберите Capsule с capsule.json.')
            return
        self.run_worker('Анализ имён и расширений. Содержимое файлов не читается…',
                        lambda: ('organization_preview', (manifest, intelligence_proposal(manifest))))

    def show_organization_preview(self, manifest, plan):
        win = tk.Toplevel(self.root)
        win.title('Archive Intelligence · Предложения')
        win.geometry('940x620')
        win.minsize(650,410)
        win.transient(self.root)
        body = ttk.Frame(win, padding=16)
        body.pack(fill='both',expand=True)
        ttk.Label(body, text='Организация файлов · предварительный просмотр',
                  font=('Segoe UI', 16, 'bold')).pack(anchor='w')
        ttk.Label(body, text='Ничего не перемещается. Категории определены по именам/расширениям; связи требуют подтверждения.',
                  style='Hint.TLabel',wraplength=850).pack(anchor='w',pady=(5,11))
        rows = plan['proposals']
        ttk.Label(body, text=f'Найдено предложений: {len(rows)} · Всего файлов: {plan["total_files"]}',
                  style='Hint.TLabel').pack(anchor='w',pady=(0,8))
        area = ttk.Frame(body)
        area.pack(fill='both',expand=True)
        listing = tk.Listbox(area, selectmode='extended',exportselection=False,
                     background='#182337',foreground='#e7efff',selectbackground='#3e5776',
                     font=('Consolas',10),activestyle='none',borderwidth=0)
        scroll=ttk.Scrollbar(area,orient='vertical',command=listing.yview)
        listing.configure(yscrollcommand=scroll.set)
        listing.pack(side='left',fill='both',expand=True)
        scroll.pack(side='right',fill='y')
        for p in rows:
            detail=p.get('category', p.get('target',''))
            listing.insert('end', f'{p["kind"]:<9} {detail:<16} {p["file_id"]}')
        info=tk.Text(body,height=5,wrap='word',background='#142032',foreground='#e5edfa',
                     borderwidth=0,padx=9,pady=9)
        info.pack(fill='x',pady=(10,8))
        def detail(*_):
            info.configure(state='normal');info.delete('1.0','end')
            inds=listing.curselection()
            if inds:
                for i in inds[:8]:
                    p=rows[i]
                    info.insert('end',f'{p["id"]} · {p["confidence"]}\n{p["reason"]}\n\n')
            else:
                info.insert('end','Выделите предложения (Ctrl / Shift), затем подтвердите применение.')
            info.configure(state='disabled')
        listing.bind('<<ListboxSelect>>',detail)
        detail()
        foot=ttk.Frame(body);foot.pack(fill='x')
        ttk.Button(foot,text='Закрыть',command=win.destroy).pack(side='right')
        def commit_selected():
            ids=[rows[i]['id'] for i in listing.curselection()]
            if not ids:
                messagebox.showinfo('Нет выбора','Выделите предложения для применения.',parent=win)
                return
            if not messagebox.askyesno('Подтвердить организацию',
                    f'Применить {len(ids)} предложений?\n\n'
                    'Файлы не перемещаются, статусы не повышаются. Обновятся реестр и HTML.',parent=win):
                return
            win.destroy()
            self.run_worker('Сохранение подтверждённых категорий и связей…',
                            lambda:('organization_applied',intelligence_apply(manifest,plan,ids)))
        ttk.Button(foot,text='Применить выбранные',style='Accent.TButton',
                   command=commit_selected).pack(side='right',padx=(0,8))

    def start_knowledge(self):
        manifest = Path(self.project.get()).expanduser() / 'capsule.json'
        if not manifest.is_file():
            messagebox.showwarning('Нет проекта', 'Выберите Capsule с capsule.json.')
            return
        self.run_worker('Подготовка очереди событий для ручной проверки…',
                        lambda: ('knowledge_preview', (manifest, knowledge_proposal(manifest))))

    def show_knowledge_preview(self, manifest, plan):
        window = tk.Toplevel(self.root)
        window.title('AI Knowledge · Рассмотрение фактов')
        window.geometry('970x670')
        window.minsize(650, 440)
        window.transient(self.root)
        body = ttk.Frame(window, padding=17)
        body.pack(fill='both', expand=True)
        ttk.Label(body, text='События для включения в память',
                  font=('Segoe UI', 16, 'bold')).pack(anchor='w')
        ttk.Label(body, text=('Отметь события и выбери «Включить» или «Отклонить». '
                  'Это не подтверждает тестирование, релиз или архитектурное решение.'),
                  style='Hint.TLabel', wraplength=890).pack(anchor='w', pady=(5, 9))
        rows = plan['pending']
        ttk.Label(body, text=f'Ожидают рассмотрения: {len(rows)} · уже рассмотрено: {plan["reviewed_current"]}',
                  style='Hint.TLabel').pack(anchor='w', pady=(0, 8))
        area = ttk.Frame(body)
        area.pack(fill='both', expand=True)
        listing = tk.Listbox(area, selectmode='extended', exportselection=False,
                             background='#182337', foreground='#e7efff',
                             selectbackground='#3e5776', font=('Consolas', 10),
                             activestyle='none', borderwidth=0)
        scroll = ttk.Scrollbar(area, orient='vertical', command=listing.yview)
        listing.configure(yscrollcommand=scroll.set)
        listing.pack(side='left', fill='both', expand=True)
        scroll.pack(side='right', fill='y')
        for row in rows:
            listing.insert('end', f'{row["kind"]:<11} {row["result"]:<8} {row["id"]}   {row["date"]}')
        ttk.Label(body, text='Факт, предлагаемый для хранения (только данные события):',
                  style='Hint.TLabel').pack(anchor='w', pady=(11, 4))
        detail = tk.Text(body, height=5, wrap='word', background='#142032',
                         foreground='#e5edfa', borderwidth=0, padx=9, pady=9)
        detail.pack(fill='x')
        def show_selection(*_):
            detail.configure(state='normal')
            detail.delete('1.0', 'end')
            selected = list(listing.curselection())
            if selected:
                for index in selected[:6]:
                    row=rows[index]
                    detail.insert('end', f'{row["id"]} · {row["verification"]}\n{row["suggested_fact"]}\n\n')
                if len(selected) > 6:
                    detail.insert('end', f'…ещё {len(selected)-6} выбранных событий')
            else:
                detail.insert('end', 'Выбери одну или несколько строк. Ctrl / Shift для множественного выбора.')
            detail.configure(state='disabled')
        listing.bind('<<ListboxSelect>>', show_selection)
        show_selection()
        note_row=ttk.Frame(body)
        note_row.pack(fill='x', pady=(10, 9))
        ttk.Label(note_row, text='Примечание', width=14).pack(side='left')
        note = tk.StringVar()
        ttk.Entry(note_row, textvariable=note).pack(side='left', fill='x', expand=True)
        foot=ttk.Frame(body)
        foot.pack(fill='x')
        ttk.Button(foot, text='Закрыть', command=window.destroy).pack(side='right')
        def commit(action):
            chosen = [rows[i]['id'] for i in listing.curselection()]
            if not chosen:
                messagebox.showinfo('Выбери события', 'Сначала выдели строки для рассмотрения.', parent=window)
                return
            verb = 'Включить в AI_WORKLOG' if action == 'include' else 'Отклонить для AI_WORKLOG'
            if not messagebox.askyesno('Подтвердить рассмотрение',
                    f'{verb}: {len(chosen)} событий?\n\n'
                    'События сохраняются в реестре, DECISIONS.md не меняется. '
                    'INDEX.html будет обновлён.', parent=window):
                return
            comment=note.get()
            window.destroy()
            self.run_worker('Сохранение отбора событий и обновление HTML…',
                            lambda: ('knowledge_applied', knowledge_apply(
                                manifest, plan,
                                includes=chosen if action == 'include' else [],
                                dismisses=chosen if action == 'dismiss' else [], note=comment)))
        ttk.Button(foot, text='Отклонить выбранные', command=lambda:commit('dismiss')).pack(side='right', padx=(0,8))
        ttk.Button(foot, text='Включить выбранные', style='Accent.TButton',
                   command=lambda:commit('include')).pack(side='right', padx=(0,8))

    def start_context(self):
        manifest = Path(self.project.get()).expanduser() / 'capsule.json'
        if not manifest.is_file():
            messagebox.showwarning('Нет проекта', 'Выберите Capsule с capsule.json.')
            return
        self.run_worker('Готовится diff документов для ИИ. Файлы пока не меняются…',
                        lambda: ('context_preview', context_preview(manifest)))

    def show_context_preview(self, plan):
        window = tk.Toplevel(self.root)
        window.title('AI Context · Предварительный просмотр изменений')
        window.geometry('940x650')
        window.minsize(580, 400)
        window.transient(self.root)
        frame = ttk.Frame(window, padding=17)
        frame.pack(fill='both', expand=True)
        ttk.Label(frame, text='Предложение по обновлению контекста',
                  font=('Segoe UI', 16, 'bold')).pack(anchor='w')
        ttk.Label(frame, text='Ручные тексты сохраняются. DECISIONS.md не меняется. '
                  'Статусы не повышаются автоматически.', style='Hint.TLabel').pack(anchor='w', pady=(4, 10))
        detail = (f'Документов с изменениями: {len(plan["changed_docs"])}. '
                  f'Реестр: {"обновится" if plan["manifest_changed"] else "без изменений"}. '
                  'INDEX.html пересоберётся после подтверждения.')
        ttk.Label(frame, text=detail).pack(anchor='w', pady=(0, 10))
        listing = ttk.Frame(frame)
        listing.pack(fill='both', expand=True)
        viewer = tk.Text(listing, wrap='none', background='#142032', foreground='#e6f2ff',
                         selectbackground='#36606d', borderwidth=0, padx=12, pady=12,
                         font=('Consolas', 10), undo=False)
        ybar = ttk.Scrollbar(listing, command=viewer.yview)
        xbar = ttk.Scrollbar(listing, orient='horizontal', command=viewer.xview)
        viewer.configure(yscrollcommand=ybar.set, xscrollcommand=xbar.set)
        viewer.grid(row=0, column=0, sticky='nsew')
        ybar.grid(row=0, column=1, sticky='ns')
        xbar.grid(row=1, column=0, sticky='ew')
        listing.grid_rowconfigure(0, weight=1)
        listing.grid_columnconfigure(0, weight=1)
        diff = '\n\n'.join(plan['changed_docs'].values())
        viewer.insert('1.0', diff or 'Текстовые документы уже актуальны. Дополнительных изменений нет.')
        viewer.configure(state='disabled')
        controls = ttk.Frame(frame)
        controls.pack(fill='x', pady=(12, 0))
        ttk.Button(controls, text='Отмена', command=window.destroy).pack(side='right')
        def confirm():
            if not messagebox.askyesno('Применить предложение?',
                'Изменить только управляемые Markdown-разделы, реестр SHA и INDEX.html?\n'
                'Исходные архивы и DECISIONS.md не будут изменены.', parent=window):
                return
            window.destroy()
            self.run_worker('Применение проверенного diff и обновление HTML…',
                            lambda: ('context_applied', context_apply(plan)))
        ttk.Button(controls, text='Подтвердить обновление', style='Accent.TButton',
                   command=confirm, state='normal' if plan['changes'] else 'disabled').pack(side='right', padx=9)

    def start_export(self):
        project = Path(self.project.get()).expanduser()
        manifest = project / 'capsule.json'
        if not manifest.is_file():
            messagebox.showwarning('Нет проекта', 'Выберите папку с capsule.json.')
            return
        self.pending_export_manifest = manifest.resolve()
        self.run_worker('Готовится предварительный просмотр AI Capsule — без изменения проекта…',
                        lambda: ('export_preview', build_package(self.pending_export_manifest)[1]))

    def confirm_export(self, info):
        if not messagebox.askyesno('Состав AI Capsule',
                f'Проект: {info["project"]}\n'
                f'Объектов: {info["registry_items"]}; файловых записей: {info["file_records"]}\n'
                f'Пакет: {info["bundle_members"]} документов/реестров, ~{info["uncompressed_bytes"]//1024} КиБ без сжатия.\n\n'
                'Бинарники и исходники не копируются. Файлы на диске не изменяются.\n'
                'Документы могут содержать персональные данные или секреты: проверьте их перед передачей ИИ.\n\n'
                'Продолжить и выбрать место сохранения?', parent=self.root):
            self.status.set('Экспорт отменён. Файлы проекта не изменены.')
            return
        target = filedialog.asksaveasfilename(title='Экспорт AI Capsule',
                     initialfile='ProjectCapsule_AI_Handoff.zip',
                     defaultextension='.zip', filetypes=[('ZIP-архивы','*.zip')])
        if not target:
            return
        output = Path(target)
        overwrite = False
        if output.exists():
            overwrite = messagebox.askyesno('Файл существует', 'Заменить существующий ZIP?')
            if not overwrite:
                return
        manifest = self.pending_export_manifest
        self.run_worker('Упаковка Markdown, скилла и реестра в переносимый AI ZIP…',
                        lambda: ('export', export_ai(manifest, output, overwrite=overwrite)))

    def poll(self):
        try:
            while True:
                kind, value=self.events.get_nowait()
                self.set_busy(False)
                if kind=='error':
                    self.status.set('Операция отклонена. Данные проекта не должны измениться.')
                    messagebox.showerror('Операция не выполнена',value)
                elif kind=='ok':
                    tag, result=value
                    if tag=='metadata_preview':
                        window,plan=result
                        if window.window.winfo_exists():
                            window.confirm(plan)
                    elif tag=='metadata_commit':
                        window,result=result
                        self.clear_plan()
                        self.status.set('Метаданные обновлены; каталог пересобран: ' + result['item_id'])
                        if window.window.winfo_exists():
                            window.refresh(result['item_id'])
                        messagebox.showinfo('Запись обновлена', 'Изменения сохранены в capsule.json и INDEX.html. Оригинальные файлы не тронуты.')
                    elif tag=='organization_preview':
                        manifest, plan=result
                        self.show_organization_preview(manifest, plan)
                    elif tag=='organization_applied':
                        self.status.set(f'Организация: {result["category_count"]} категорий, {result["link_count"]} связей')
                        messagebox.showinfo('Файлы организованы', 'Подтверждённые записи сохранены, INDEX.html обновлён. Файлы не менялись.')
                    elif tag=='knowledge_preview':
                        manifest, plan=result
                        self.show_knowledge_preview(manifest, plan)
                    elif tag=='knowledge_applied':
                        self.status.set('Рассмотрение завершено: ' + str(len(result['included'])) + ' включено, ' + str(len(result['dismissed'])) + ' отклонено.')
                        messagebox.showinfo('Знания обновлены',
                            'AI_WORKLOG.md, реестр рассмотрения и INDEX.html обновлены.\n'
                            'DECISIONS.md и статусы релизов не менялись.')
                    elif tag=='context_preview':
                        self.show_context_preview(result)
                    elif tag=='context_applied':
                        self.status.set('Контекст обновлён: ' + ', '.join(result['updated_files']))
                        messagebox.showinfo('Контекст обновлён',
                            'PROJECT_STATE.md / SOURCE_MAP.md / AI_CONTEXT_REVIEW.md синхронизированы.\n'
                            'DECISIONS.md не изменён. Проверяй предложения перед переносом в другие LLM.')
                    elif tag=='export_preview':
                        self.confirm_export(result)
                    elif tag=='export':
                        self.status.set(f'AI Capsule создан: {result["output"]} ({self.size(result["zip_bytes"])}).')
                        messagebox.showinfo('AI Capsule готов', 'Пакет сформирован без изменения исходной Capsule.\nВ ZIP нет бинарников и исходников по умолчанию.')
                    elif tag=='plan':
                        self.plan=result
                        self.tree.delete(*self.tree.get_children())
                        for e in result['entries']:
                            self.tree.insert('', 'end', values=(e['name'], self.size(e['bytes']), result['target_dir']))
                        self.status.set(f'Готово к импорту: {result["file_count"]} файлов · {self.size(result["uncompressed_bytes"])} · SHA-256 архива {result["archive_sha256"][:16]}…')
                        self.commit_button.configure(state='normal')
                    else:
                        self.plan=None
                        self.commit_button.configure(state='disabled')
                        self.status.set(f'Импорт завершён: {result["files_imported"]} файлов. Каталог обновлён: {result["catalog"]}')
                        messagebox.showinfo('Импорт завершён','Файлы добавлены, capsule.json и INDEX.html обновлены. Статусы функционального теста не изменены.')
        except queue.Empty:
            pass
        self.root.after(120, self.poll)

    @staticmethod
    def size(n):
        if n<1024:
            return f'{n} Б'
        for unit in ('КБ','МБ','ГБ'):
            n=n/1024
            if n<1024:
                return f'{n:.1f} {unit}'
        return f'{n:.1f} ТБ'

    def open_catalog(self):
        site=Path(self.project.get())/'INDEX.html'
        if not site.is_file():
            messagebox.showwarning('Каталог не найден','Сначала выберите существующий проект или создайте новый.')
        else:
            webbrowser.open(site.resolve().as_uri())



class MetadataEditor:
    """Straightforward master/detail editor. The page remains read-only; edits run locally."""
    def __init__(self, owner, manifest):
        self.owner=owner
        self.manifest=manifest.resolve()
        self.window=tk.Toplevel(owner.root)
        self.window.title('Записи и версии · Project Capsule')
        self.window.geometry('1120x735')
        self.window.minsize(780, 580)
        self.window.configure(background='#101827')
        self.data={}
        self.active=None
        self.fields={}
        self.status_fields={}
        main=ttk.Frame(self.window, padding=17)
        main.pack(fill='both',expand=True)
        ttk.Label(main,text='ЗАПИСИ И ВЕРСИИ',font=('Segoe UI',18,'bold')).pack(anchor='w')
        ttk.Label(main,text='Выбери запись слева → измени сведения → просмотри изменения → подтверди сохранение.',style='Hint.TLabel').pack(anchor='w',pady=(3,12))
        content=ttk.Panedwindow(main,orient='horizontal')
        content.pack(fill='both',expand=True)
        left=ttk.Frame(content, padding=6)
        right=ttk.Frame(content,padding=6)
        content.add(left,weight=1)
        content.add(right,weight=3)
        self.list=ttk.Treeview(left,columns=('name','ver'),show='headings',selectmode='browse')
        self.list.heading('name',text='Запись');self.list.heading('ver',text='Версия')
        self.list.column('name',width=195,stretch=True);self.list.column('ver',width=80,stretch=False)
        scrollbar=ttk.Scrollbar(left,orient='vertical',command=self.list.yview)
        self.list.configure(yscrollcommand=scrollbar.set)
        self.list.pack(side='left',fill='both',expand=True)
        scrollbar.pack(side='right',fill='y')
        self.list.bind('<<TreeviewSelect>>',self.choose)
        self.tabs=ttk.Notebook(right)
        self.tabs.pack(fill='both',expand=True)
        basic=ttk.Frame(self.tabs,padding=12);status_tab=ttk.Frame(self.tabs,padding=12);relations=ttk.Frame(self.tabs,padding=12)
        self.tabs.add(basic,text='Описание');self.tabs.add(status_tab,text='Статусы');self.tabs.add(relations,text='Связи и файлы')
        for name,label in [('title','Название'),('version','Версия'),('type','Тип'),('platform','Платформа'),('collection','Раздел'),('series_id','Группа версий'),('release_date','Дата YYYY-MM-DD'),('tags','Теги через запятую')]:
            row=ttk.Frame(basic);row.pack(fill='x',pady=3)
            ttk.Label(row,text=label,width=19).pack(side='left')
            var=tk.StringVar();self.fields[name]=var
            if name=='collection':
                ctrl=ttk.Combobox(row,textvariable=var,values=[],state='readonly')
                self.collection_widget=ctrl
            else:ctrl=ttk.Entry(row,textvariable=var)
            ctrl.pack(side='left',fill='x',expand=True)
        ttk.Label(basic,text='Описание').pack(anchor='w',pady=(10,3))
        self.description=tk.Text(basic,height=5,wrap='word',background='#192437',foreground='#eaf2ff',insertbackground='#eaf2ff',relief='flat',padx=9,pady=8)
        self.description.pack(fill='both',expand=True)
        ttk.Label(status_tab,text='Статусы независимы: наличие ≠ SHA-256 ≠ запуск ≠ приёмка.',style='Hint.TLabel',wraplength=620).pack(anchor='w',pady=(0,12))
        for key,label,vals in [('channel','Канал',['unknown','stable','beta','experimental','patch','archived']),('integrity','Целостность',['unknown','hash_recorded','hash_verified','mismatch','missing']),('functional','Тестирование',['not_tested','passed','failed','partial']),('review','Приёмка',['unreviewed','accepted','rejected','changes_requested'])]:
            row=ttk.Frame(status_tab);row.pack(fill='x',pady=7)
            ttk.Label(row,text=label,width=18).pack(side='left')
            var=tk.StringVar();self.status_fields[key]=var
            ttk.Combobox(row,textvariable=var,values=vals,state='readonly',width=25).pack(side='left')
        ttk.Label(status_tab,text='Основание изменения (обязательно при повышении до stable / hash_verified / passed / accepted):',style='Hint.TLabel',wraplength=650).pack(anchor='w',pady=(25,4))
        self.evidence=tk.Text(status_tab,height=5,wrap='word',background='#192437',foreground='#eaf2ff',insertbackground='#eaf2ff',relief='flat',padx=9,pady=8)
        self.evidence.pack(fill='both',expand=True)
        for field,label in [('file_ids','ID прикреплённых файлов (через запятую)'),('preview_file_id','ID превью-изображения'),('supersedes','ID предыдущей версии')]:
            ttk.Label(relations,text=label).pack(anchor='w',pady=(8,4))
            var=tk.StringVar();self.fields[field]=var
            row=ttk.Frame(relations);row.pack(fill='x')
            ttk.Entry(row,textvariable=var).pack(side='left',fill='x',expand=True)
            command = self.pick_linked_files if field=='file_ids' else self.pick_preview_file if field=='preview_file_id' else self.pick_previous_version
            ttk.Button(row,text='Выбрать…',command=command).pack(side='right',padx=(7,0))
        ttk.Label(relations,text='Используйте кнопки «Выбрать» для связей. Физически файлы не перемещаются.',style='Hint.TLabel',wraplength=620).pack(anchor='w',pady=(20,10))
        btnrow=ttk.Frame(main)
        btnrow.pack(fill='x',pady=(12,0))
        ttk.Button(btnrow,text='Обновить список',command=self.refresh).pack(side='left')
        ttk.Button(btnrow,text='Закрыть',command=self.window.destroy).pack(side='right')
        ttk.Button(btnrow,text='Проверить и сохранить',style='Accent.TButton',command=self.save).pack(side='right',padx=(0,9))
        self.refresh()

    def refresh(self,selected=None):
        self.data=json.loads(self.manifest.read_text(encoding='utf-8'))
        itemlist=self.data.get('items',[])
        self.list.delete(*self.list.get_children())
        self.collection_widget.configure(values=[c['id'] for c in self.data.get('collections',[])])
        for i in itemlist:
            self.list.insert('', 'end', iid=i['id'], values=(i['title'],i.get('version','—')))
        wanted=selected or self.active or (itemlist[0]['id'] if itemlist else None)
        self.active=None
        if wanted and self.list.exists(wanted):
            self.list.selection_set(wanted);self.list.focus(wanted);self.list.see(wanted);self.fill(wanted)

    def choose(self,event=None):
        selected=self.list.selection()
        if selected and selected[0]!=self.active:
            self.fill(selected[0])

    def fill(self,id):
        item=next((it for it in self.data['items'] if it['id']==id),None)
        if item is None:return
        self.active=id
        for k in ('title','version','type','platform','collection','series_id','release_date'):
            self.fields[k].set(item.get(k,''))
        self.fields['tags'].set(', '.join(item.get('tags',[])))
        self.fields['file_ids'].set(', '.join(item.get('file_ids',[])))
        self.fields['preview_file_id'].set(item.get('preview_file_id',''))
        self.fields['supersedes'].set(next((r['item_id'] for r in item.get('relations',[]) if r.get('type')=='supersedes'),''))
        self.description.delete('1.0','end');self.description.insert('1.0',item.get('description',''))
        self.evidence.delete('1.0','end')
        for k,var in self.status_fields.items():var.set(item.get('status',{}).get(k,''))

    def _picker(self, caption, options, selected, multiple, callback):
        win=tk.Toplevel(self.window)
        win.title(caption)
        win.geometry('680x510');win.minsize(460,360)
        win.transient(self.window);win.grab_set()
        frame=ttk.Frame(win,padding=14);frame.pack(fill='both',expand=True)
        ttk.Label(frame,text=caption,font=('Segoe UI',13,'bold')).pack(anchor='w',pady=(0,8))
        q=tk.StringVar()
        ttk.Entry(frame,textvariable=q).pack(fill='x',pady=(0,9))
        listframe=ttk.Frame(frame);listframe.pack(fill='both',expand=True)
        box=tk.Listbox(listframe,selectmode=('extended' if multiple else 'browse'),background='#192437',foreground='#eaf2ff',selectbackground='#397479',highlightthickness=0,exportselection=False,font=('Segoe UI',10))
        bar=ttk.Scrollbar(listframe,orient='vertical',command=box.yview);box.configure(yscrollcommand=bar.set)
        box.pack(side='left',fill='both',expand=True);bar.pack(side='right',fill='y')
        showing=[]
        chosen=set(selected)
        def render(*_):
            nonlocal showing
            if multiple:
                chosen.update(showing[i][0] for i in box.curselection())
            query=q.get().strip().casefold()
            showing=[entry for entry in options if query in (entry[0]+' '+entry[1]).casefold()]
            box.delete(0,'end')
            for i,(id,label) in enumerate(showing):
                box.insert('end',label)
                if id in chosen:box.selection_set(i)
        def apply():
            if multiple:
                # Apply filtered selections without dropping hidden previous selections.
                for id,_ in showing:chosen.discard(id)
                chosen.update(showing[i][0] for i in box.curselection())
                result=[id for id,_ in options if id in chosen]
            else:
                idx=box.curselection()
                result=showing[idx[0]][0] if idx else ''
            callback(result)
            win.destroy()
        q.trace_add('write',render);render()
        row=ttk.Frame(frame);row.pack(fill='x',pady=(12,0))
        ttk.Button(row,text='Отмена',command=win.destroy).pack(side='right')
        ttk.Button(row,text='Применить выбор',style='Accent.TButton',command=apply).pack(side='right',padx=(0,9))

    def pick_linked_files(self):
        options=[(f['id'],(f.get('display_name') or f['path'].split('/')[-1])+' · '+f['path']+' ['+f['id']+']') for f in self.data.get('files',[])]
        selected=[x.strip() for x in self.fields['file_ids'].get().split(',') if x.strip()]
        self._picker('Прикреплённые файлы · можно выбрать несколько',options,selected,True,lambda chosen:self.fields['file_ids'].set(', '.join(chosen)))

    def pick_preview_file(self):
        linked={x.strip() for x in self.fields['file_ids'].get().split(',') if x.strip()}
        options=[(f['id'],f.get('display_name') or f['path']) for f in self.data.get('files',[]) if f['id'] in linked and Path(f['path']).suffix.lower() in {'.png','.jpg','.jpeg','.webp','.gif','.avif'}]
        options.insert(0,('', '(без изображения)'))
        self._picker('Обложка из прикреплённых изображений',options,[],False,lambda chosen:self.fields['preview_file_id'].set(chosen))

    def pick_previous_version(self):
        current=next(it for it in self.data['items'] if it['id']==self.active)
        options=[(it['id'],it['title']+' · '+it.get('version','')+' · '+it['id']) for it in self.data['items'] if it['id']!=self.active and it['type']==self.fields['type'].get()]
        options.insert(0,('', '(нет предыдущей версии)'))
        self._picker('Ссылка на предыдущую версию',options,[],False,lambda chosen:self.fields['supersedes'].set(chosen))

    def changes(self):
        original=next(it for it in self.data['items'] if it['id']==self.active)
        updates={}
        for k in ('title','version','type','platform','collection','series_id','release_date'):
            val=self.fields[k].get().strip()
            if val!=original.get(k,''):
                updates[k]=val
        desc=self.description.get('1.0','end-1c').strip()
        if desc!=original.get('description',''):
            updates['description']=desc
        tags=[t.strip() for t in self.fields['tags'].get().split(',') if t.strip()]
        if tags!=original.get('tags',[]):updates['tags']=tags
        files=[f.strip() for f in self.fields['file_ids'].get().split(',') if f.strip()]
        if files!=original.get('file_ids',[]):updates['file_ids']=files
        pv=self.fields['preview_file_id'].get().strip()
        if pv!=original.get('preview_file_id',''):updates['preview_file_id']=pv
        old=next((r['item_id'] for r in original.get('relations',[]) if r.get('type')=='supersedes'),'')
        if self.fields['supersedes'].get().strip()!=old:updates['supersedes']=self.fields['supersedes'].get().strip()
        statuses={k:var.get() for k,var in self.status_fields.items() if var.get()!=original.get('status',{}).get(k)}
        if statuses:updates['status']=statuses
        return updates

    def save(self):
        if not self.active:return
        changes=self.changes()
        if not changes:
            messagebox.showinfo('Нет изменений','Эта запись не изменена.',parent=self.window);return
        evidence=self.evidence.get('1.0','end-1c').strip()
        selected=self.active
        self.owner.run_worker('Проверка метаданных перед сохранением…',lambda:('metadata_preview',(self,metadata_preview(self.manifest,selected,changes,evidence))))

    def confirm(self,plan):
        lines=[]
        for field,diff in plan['diff'].items():
            lines.append(f'{field}: {str(diff["old"])[:70]} → {str(diff["new"])[:70]}')
        msg = 'Изменения в записи ' + plan['item_id'] + '\n\n' + '\n'.join(lines[:12])
        if len(lines)>12:msg+='\n…'
        msg+='\n\nЗаписать метаданные и пересобрать INDEX.html?'
        if not messagebox.askyesno('Подтверждение изменений',msg,parent=self.window):return
        self.owner.run_worker('Сохранение метаданных и обновление INDEX.html…',lambda:('metadata_commit',(self,metadata_commit(plan))))

def main():
    root=tk.Tk()
    CapsuleWizard(root)
    root.mainloop()


if __name__=='__main__':
    main()
