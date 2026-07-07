import tkinter as tk
from tkinter import ttk, scrolledtext, messagebox, simpledialog
from datetime import datetime
from typing import Optional
import threading
import subprocess
import os
import uuid
import webbrowser

from models import Project, Task, TaskStatus, ProjectStatus, ActivityLog
from project_manager_engine import check_opencode_available
from task_delegator import TaskDelegator
from kernal import Kernel
from kernel_patch import PatchDescriptor, PatchChange, PatchType, create_patch, PatchResult
from modules import EngineModule, DelegatorModule


# ── Colour palette (Matrix Theme — there is no spoon) ───────────────
BG_DARK = "#0a0a0a"
BG_MID = "#0d1a0d"
BG_LIGHT = "#0f2a0f"
FG_PRIMARY = "#00ff41"
FG_SECONDARY = "#00cc33"
ACCENT = "#00ff41"
ACCENT_GREEN = "#00ff41"
ACCENT_RED = "#ff0033"
ACCENT_YELLOW = "#ffcc00"
ACCENT_BLUE = "#00ff41"
GLYPH_DIM = "#0a3a0a"
GLYPH_BRIGHT = "#33ff66"

TASK_COLORS = {
    TaskStatus.PENDING: ACCENT_YELLOW,
    TaskStatus.IN_PROGRESS: ACCENT_BLUE,
    TaskStatus.COMPLETED: ACCENT_GREEN,
    TaskStatus.FAILED: ACCENT_RED,
    TaskStatus.BLOCKED: "#cc66ff",
}


# ── Custom styled widgets ───────────────────────────────────────────

class StyledButton(tk.Button):
    def __init__(self, parent, text, command=None, accent=False, **kwargs):
        bg = ACCENT if accent else BG_LIGHT
        fg = FG_PRIMARY
        super().__init__(
            parent, text=text, command=command,
            bg=bg, fg=fg, relief=tk.FLAT, padx=12, pady=4,
            font=("Consolas", 10), cursor="hand2", activebackground=BG_MID,
            activeforeground=FG_PRIMARY, bd=0, **kwargs
        )
        self.bind("<Enter>", lambda e: self.configure(bg=ACCENT if accent else "#0d3a0d"))
        self.bind("<Leave>", lambda e: self.configure(bg=bg))


class StyledLabel(tk.Label):
    def __init__(self, parent, text, heading=False, **kwargs):
        font = ("Consolas", 12, "bold") if heading else ("Consolas", 10)
        fg = ACCENT if heading else FG_SECONDARY
        super().__init__(parent, text=text, font=font, fg=fg, bg=BG_DARK, **kwargs)


class StyledFrame(tk.Frame):
    def __init__(self, parent, mid=False, light=False, bordered=False, **kwargs):
        bg = BG_MID if mid else (BG_LIGHT if light else BG_DARK)
        ht = 1 if bordered else 0
        hb = ACCENT if bordered else BG_DARK
        super().__init__(parent, bg=bg, highlightbackground=hb,
                         highlightthickness=ht, highlightcolor=hb, **kwargs)


# ── Main Application ────────────────────────────────────────────────

class ProjectManagerGUI:
    def __init__(self, root: tk.Tk, kernel: Kernel):
        self.root = root
        self.root.title("Mr. Meseeks // opencode")
        self.root.geometry("1400x850")
        self.root.minsize(1000, 600)
        self.root.configure(bg=BG_DARK)

        self.kernel = kernel
        self.engine_mod: EngineModule = kernel.get("engine")
        self.delegator_mod: DelegatorModule = kernel.get("delegator")

        # Shared activity log visible across all components
        self.activity_log = ActivityLog(max_entries=3000)

        self.engine = self.engine_mod.engine if self.engine_mod else ProjectManagerEngine(log=self.activity_log)
        self.engine.log = self.activity_log
        self.delegator = self.delegator_mod.delegator if self.delegator_mod else TaskDelegator(log=self.activity_log)
        self.delegator.log = self.activity_log
        self.current_project: Optional[Project] = None
        self.opencode_installed = check_opencode_available()

        self._build_menu()
        self._build_ui()
        self._refresh_project_list()

        if not self.opencode_installed:
            self.root.after(500, self._show_opencode_notification)

        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    # ── Menu Bar ───────────────────────────────────────────────────

    def _build_menu(self):
        menubar = tk.Menu(self.root, bg=BG_MID, fg=FG_PRIMARY, activebackground=ACCENT,
                          activeforeground=BG_DARK)
        self.root.config(menu=menubar)

        file_menu = tk.Menu(menubar, tearoff=0, bg=BG_MID, fg=FG_PRIMARY,
                           activebackground=ACCENT, activeforeground=BG_DARK)
        file_menu.add_command(label="New Project", command=self._new_project_dialog, accelerator="Ctrl+N")
        file_menu.add_separator()
        file_menu.add_command(label="Exit", command=self._on_close)
        menubar.add_cascade(label="File", menu=file_menu)

        project_menu = tk.Menu(menubar, tearoff=0, bg=BG_MID, fg=FG_PRIMARY,
                              activebackground=ACCENT, activeforeground=BG_DARK)
        project_menu.add_command(label="Decompose Goal", command=self._decompose_current)
        project_menu.add_command(label="Delegate Next Tasks", command=self._delegate_next_tasks)
        project_menu.add_separator()
        project_menu.add_command(label="Ask Mr. Meseeks", command=self._ask_ai_dialog)
        menubar.add_cascade(label="Project", menu=project_menu)

        kernal_menu = tk.Menu(menubar, tearoff=0, bg=BG_MID, fg=FG_PRIMARY,
                              activebackground=ACCENT, activeforeground=BG_DARK)
        kernal_menu.add_command(label="Patch Kernal", command=self._patch_kernal_dialog, accelerator="Ctrl+K")
        kernal_menu.add_command(label="Module Status", command=self._show_module_status)
        kernal_menu.add_separator()
        kernal_menu.add_command(label="View Patch History", command=self._show_patch_history)
        menubar.add_cascade(label="Kernal", menu=kernal_menu)

        self.root.bind("<Control-k>", lambda e: self._patch_kernal_dialog())
        self.root.bind("<Control-K>", lambda e: self._patch_kernal_dialog())

        help_menu = tk.Menu(menubar, tearoff=0, bg=BG_MID, fg=FG_PRIMARY,
                           activebackground=ACCENT, activeforeground=BG_DARK)
        help_menu.add_command(label="View AI Platforms", command=self._show_ai_platforms)
        if not check_opencode_available():
            help_menu.add_command(label="Install opencode CLI", command=self._install_opencode_ui)
            help_menu.add_separator()
        help_menu.add_command(label="About", command=self._show_about)
        menubar.add_cascade(label="Help", menu=help_menu)

        self.root.bind("<Control-n>", lambda e: self._new_project_dialog())

    # ── UI Layout ──────────────────────────────────────────────────

    def _build_ui(self):
        # Main container
        main_container = StyledFrame(self.root, bordered=True)
        main_container.pack(fill=tk.BOTH, expand=True, padx=2, pady=2)

        # ── Left Panel (Project List) ──
        left_panel = StyledFrame(main_container, mid=True)
        left_panel.pack(side=tk.LEFT, fill=tk.Y, padx=(0, 1))

        StyledLabel(left_panel, text="Projects", heading=True).pack(pady=(12, 8), padx=12, anchor=tk.W)

        self.project_listbox = tk.Listbox(
            left_panel, bg=BG_LIGHT, fg=FG_PRIMARY,
            selectbackground=ACCENT, selectforeground=BG_DARK,
            relief=tk.FLAT, bd=0, font=("Consolas", 10),
            width=28, height=30, highlightthickness=0,
        )
        self.project_listbox.pack(fill=tk.BOTH, expand=True, padx=8, pady=(0, 8))
        self.project_listbox.bind("<<ListboxSelect>>", self._on_project_select)

        btn_frame = StyledFrame(left_panel, mid=True)
        btn_frame.pack(fill=tk.X, padx=8, pady=(0, 12))

        StyledButton(btn_frame, text="+ New Project", command=self._new_project_dialog, accent=True).pack(fill=tk.X, pady=2)
        StyledButton(btn_frame, text="Delete Project", command=self._delete_project).pack(fill=tk.X, pady=2)

        # ── Right Panel (Main Content) ──
        right_panel = StyledFrame(main_container)
        right_panel.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True)

        # Project header
        self.header_frame = StyledFrame(right_panel)
        self.header_frame.pack(fill=tk.X, padx=16, pady=(12, 4))

        self.project_title_label = StyledLabel(self.header_frame, text="No project selected", heading=True)
        self.project_title_label.pack(anchor=tk.W)

        self.project_status_label = StyledLabel(self.header_frame, text="")
        self.project_status_label.pack(anchor=tk.W)

        # Notebook (tabs)
        self.notebook = ttk.Notebook(right_panel)
        self.notebook.pack(fill=tk.BOTH, expand=True, padx=12, pady=8)

        style = ttk.Style()
        style.theme_use("default")
        style.configure("TNotebook", background=BG_DARK, borderwidth=0, darkcolor=BG_DARK, lightcolor=BG_DARK)
        style.configure("TNotebook.Tab", background=BG_LIGHT, foreground=FG_SECONDARY,
                       padding=[12, 4], font=("Consolas", 10))
        style.map("TNotebook.Tab", background=[("selected", ACCENT)],
                 foreground=[("selected", BG_DARK)])
        style.configure("TNotebook.Tab", borderwidth=0)

        # Tab 1: Tasks
        self.tasks_frame = StyledFrame(self.notebook, mid=True)
        self.notebook.add(self.tasks_frame, text="Tasks")

        self._build_tasks_tab()

        # Tab 2: AI Chat
        self.chat_frame = StyledFrame(self.notebook, mid=True)
        self.notebook.add(self.chat_frame, text="AI Chat")

        self._build_chat_tab()

        # Tab 3: Sessions
        self.sessions_frame = StyledFrame(self.notebook, mid=True)
        self.notebook.add(self.sessions_frame, text="Sessions")

        self._build_sessions_tab()

        # Tab 4: Activity Log
        self.activity_frame = StyledFrame(self.notebook, mid=True)
        self.notebook.add(self.activity_frame, text="Activity Log")

        self._build_activity_log_tab()

        # Status bar
        status_bar = StyledFrame(self.root, mid=True, bordered=True)
        status_bar.pack(side=tk.BOTTOM, fill=tk.X)

        self.status_label = StyledLabel(status_bar, text="Ready")
        self.status_label.pack(side=tk.LEFT, padx=(12, 4), pady=4)

        # Progress bar
        style.configure("green.Horizontal.TProgressbar", background=ACCENT,
                       troughcolor=BG_LIGHT, lightcolor=GLYPH_BRIGHT, darkcolor=GLYPH_DIM,
                       bordercolor=BG_DARK)

        self.progress_var = tk.DoubleVar(value=0.0)
        self.progress_bar = ttk.Progressbar(
            status_bar, variable=self.progress_var,
            length=160, mode="determinate", style="green.Horizontal.TProgressbar",
        )
        self.progress_bar.pack(side=tk.LEFT, padx=4, pady=4)

        # Task stats
        self.task_stats_label = StyledLabel(status_bar, text="")
        self.task_stats_label.pack(side=tk.LEFT, padx=4)

        # Separator
        sep = StyledLabel(status_bar, text="|")
        sep.pack(side=tk.LEFT, padx=4)

        # Session stats
        self.session_stats_label = StyledLabel(status_bar, text="")
        self.session_stats_label.pack(side=tk.LEFT, padx=4)

        # Right: kernel / opencode status
        self.opencode_status = StyledLabel(status_bar, text="")
        self.opencode_status.pack(side=tk.RIGHT, padx=12, pady=4)

        self._update_opencode_status()
        self._start_status_refresh()

    # ── Tasks Tab ──────────────────────────────────────────────────

    def _build_tasks_tab(self):
        toolbar = StyledFrame(self.tasks_frame, mid=True)
        toolbar.pack(fill=tk.X, pady=(8, 4), padx=8)

        StyledButton(toolbar, text="Decompose Goal", command=self._decompose_current).pack(side=tk.LEFT, padx=2)
        StyledButton(toolbar, text="Delegate Ready Tasks", command=self._delegate_next_tasks).pack(side=tk.LEFT, padx=2)
        StyledButton(toolbar, text="Refresh", command=self._refresh_task_view).pack(side=tk.LEFT, padx=2)
        StyledButton(toolbar, text="Show Log", command=self._switch_to_log_tab, accent=True).pack(side=tk.LEFT, padx=2)

        # Task tree
        tree_frame = StyledFrame(self.tasks_frame, mid=True)
        tree_frame.pack(fill=tk.BOTH, expand=True, padx=8, pady=4)

        columns = ("id", "title", "status", "dependencies", "priority")
        self.task_tree = ttk.Treeview(tree_frame, columns=columns, show="headings",
                                     selectmode="browse")

        for col, heading, width in [
            ("id", "ID", 60), ("title", "Task", 350),
            ("status", "Status", 100), ("dependencies", "Dependencies", 150),
            ("priority", "Priority", 70),
        ]:
            self.task_tree.heading(col, text=heading)
            self.task_tree.column(col, width=width, anchor=tk.W if col != "priority" else tk.CENTER)

        style = ttk.Style()
        style.configure("Treeview", background=BG_LIGHT, foreground=FG_PRIMARY,
                       fieldbackground=BG_LIGHT, rowheight=28, font=("Consolas", 10))
        style.map("Treeview", background=[("selected", ACCENT)],
                 foreground=[("selected", BG_DARK)])
        style.configure("Treeview.Heading", background=BG_MID, foreground=FG_PRIMARY,
                       font=("Consolas", 10, "bold"))
        style.map("Treeview.Heading", background=[("active", GLYPH_DIM)])

        style.configure("Vertical.TScrollbar", background=BG_LIGHT, troughcolor=BG_DARK,
                       arrowcolor=FG_PRIMARY, bordercolor=BG_DARK, lightcolor=GLYPH_DIM, darkcolor=BG_DARK)
        style.configure("Horizontal.TScrollbar", background=BG_LIGHT, troughcolor=BG_DARK,
                       arrowcolor=FG_PRIMARY, bordercolor=BG_DARK, lightcolor=GLYPH_DIM, darkcolor=BG_DARK)

        vsb = ttk.Scrollbar(tree_frame, orient=tk.VERTICAL, command=self.task_tree.yview)
        self.task_tree.configure(yscrollcommand=vsb.set)
        self.task_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        vsb.pack(side=tk.RIGHT, fill=tk.Y)

        self.task_tree.bind("<Double-1>", self._on_task_double_click)

        # Detail panel
        self.task_detail_frame = StyledFrame(self.tasks_frame, light=True, height=120)
        self.task_detail_frame.pack(fill=tk.X, padx=8, pady=(0, 8))

        StyledLabel(self.task_detail_frame, text="Select a task to see details", heading=False).pack(pady=20)

    # ── Chat Tab ───────────────────────────────────────────────────

    def _build_chat_tab(self):
        # Chat display
        chat_display_frame = StyledFrame(self.chat_frame, mid=True)
        chat_display_frame.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)

        self.chat_display = scrolledtext.ScrolledText(
            chat_display_frame, bg=BG_LIGHT, fg=FG_PRIMARY,
            font=("Consolas", 10), wrap=tk.WORD,
            relief=tk.FLAT, bd=0, padx=10, pady=10,
            state=tk.DISABLED, height=20, insertbackground=FG_PRIMARY,
        )
        self.chat_display.pack(fill=tk.BOTH, expand=True)

        # Tag configs
        self.chat_display.tag_config("user", foreground=GLYPH_BRIGHT, font=("Consolas", 10, "bold"))
        self.chat_display.tag_config("assistant", foreground=ACCENT_GREEN)
        self.chat_display.tag_config("system", foreground=FG_SECONDARY, font=("Consolas", 9, "italic"))
        self.chat_display.tag_config("timestamp", foreground=GLYPH_DIM, font=("Consolas", 8))

        # Input area
        input_frame = StyledFrame(self.chat_frame, light=True)
        input_frame.pack(fill=tk.X, padx=8, pady=(0, 8))

        self.chat_input = tk.Text(
            input_frame, height=3, bg=BG_LIGHT, fg=FG_PRIMARY,
            font=("Consolas", 10), wrap=tk.WORD,
            relief=tk.FLAT, bd=0, padx=8, pady=8,
            insertbackground=FG_PRIMARY,
        )
        self.chat_input.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 8))

        self.chat_input.bind("<Return>", lambda e: self._send_chat_message() if not e.state & 0x1 else None)

        send_btn = StyledButton(input_frame, text="Send", command=self._send_chat_message, accent=True)
        send_btn.pack(side=tk.RIGHT, padx=4)

    # ── Sessions Tab ───────────────────────────────────────────────

    def _build_sessions_tab(self):
        toolbar = StyledFrame(self.sessions_frame, mid=True)
        toolbar.pack(fill=tk.X, pady=(8, 4), padx=8)

        StyledButton(toolbar, text="Refresh", command=self._refresh_sessions_view).pack(side=tk.LEFT, padx=2)

        # Sessions list
        cols = ("id", "task_id", "status", "current_action", "started", "duration")
        self.session_tree = ttk.Treeview(self.sessions_frame, columns=cols, show="headings",
                                        selectmode="browse")

        for col, heading, width in [
            ("id", "Session ID", 100), ("task_id", "Task", 70),
            ("status", "Status", 80), ("current_action", "Current Action", 320),
            ("started", "Started", 150), ("duration", "Duration", 80),
        ]:
            self.session_tree.heading(col, text=heading)
            self.session_tree.column(col, width=width)

        style = ttk.Style()
        style.configure("Session.Treeview", background=BG_LIGHT, foreground=FG_PRIMARY,
                       fieldbackground=BG_LIGHT, rowheight=28, font=("Consolas", 10))
        style.map("Session.Treeview", background=[("selected", ACCENT)],
                 foreground=[("selected", BG_DARK)])

        self.session_tree.pack(fill=tk.BOTH, expand=True, padx=8, pady=4)

        # Log view
        StyledLabel(self.sessions_frame, text="Session Log:").pack(anchor=tk.W, padx=12, pady=(4, 0))

        self.session_log = scrolledtext.ScrolledText(
            self.sessions_frame, height=8, bg=BG_LIGHT, fg=FG_PRIMARY,
            font=("Consolas", 9), wrap=tk.WORD,
            relief=tk.FLAT, bd=0, padx=8, pady=8,
            state=tk.DISABLED, insertbackground=FG_PRIMARY,
        )
        self.session_log.pack(fill=tk.BOTH, expand=True, padx=8, pady=(4, 8))

        self.session_tree.bind("<<TreeviewSelect>>", self._on_session_select)

    # ── Activity Log Tab ────────────────────────────────────────────

    def _build_activity_log_tab(self):
        toolbar = StyledFrame(self.activity_frame, mid=True)
        toolbar.pack(fill=tk.X, pady=(8, 4), padx=8)

        StyledButton(toolbar, text="Clear Log", command=self._clear_activity_log).pack(side=tk.LEFT, padx=2)
        StyledButton(toolbar, text="Auto-Scroll", command=self._toggle_log_autoscroll).pack(side=tk.LEFT, padx=2)
        self._log_autoscroll = True

        # Filter dropdown
        StyledLabel(toolbar, text="Filter:").pack(side=tk.LEFT, padx=(16, 4))
        self.log_filter_var = tk.StringVar(value="all")
        filter_combo = ttk.Combobox(toolbar, textvariable=self.log_filter_var,
                                    values=["all", "engine", "delegator", "opencode", "gui"],
                                    state="readonly", width=12,
                                    font=("Consolas", 9), foreground=BG_LIGHT)
        filter_combo.pack(side=tk.LEFT, padx=2)
        filter_combo.bind("<<ComboboxSelected>>", lambda e: self._refresh_activity_log())
        self.log_filter_var.trace_add("write", lambda *a: self._refresh_activity_log())

        # Log display
        self.log_text = scrolledtext.ScrolledText(
            self.activity_frame, bg=BG_DARK, fg=FG_PRIMARY,
            font=("Consolas", 9), wrap=tk.WORD,
            relief=tk.FLAT, bd=0, padx=8, pady=8,
            state=tk.DISABLED, insertbackground=FG_PRIMARY,
        )
        self.log_text.pack(fill=tk.BOTH, expand=True, padx=8, pady=(0, 8))

        # Tag styles
        self.log_text.tag_config("ts", foreground=GLYPH_DIM, font=("Consolas", 8))
        self.log_text.tag_config("engine", foreground=ACCENT)
        self.log_text.tag_config("delegator", foreground=ACCENT_BLUE)
        self.log_text.tag_config("opencode", foreground=ACCENT_YELLOW)
        self.log_text.tag_config("gui", foreground=FG_SECONDARY)

        # Wire up live listener
        def on_new_entry(entry):
            self.root.after(0, lambda: self._append_log_entry(entry))
        self.activity_log.listen(on_new_entry)

    def _append_log_entry(self, entry):
        if self.log_filter_var.get() != "all" and entry.category != self.log_filter_var.get():
            return
        self.log_text.config(state=tk.NORMAL)
        ts = entry.timestamp.strftime("%H:%M:%S")
        self.log_text.insert(tk.END, f"[{ts}] ", "ts")
        self.log_text.insert(tk.END, f"{entry.category.upper():>10} ", entry.category)
        self.log_text.insert(tk.END, f"{entry.message}\n")
        if self._log_autoscroll:
            self.log_text.see(tk.END)
        self.log_text.config(state=tk.DISABLED)

    def _refresh_activity_log(self):
        self.log_text.config(state=tk.NORMAL)
        self.log_text.delete("1.0", tk.END)
        flt = self.log_filter_var.get()
        for entry in self.activity_log.entries():
            if flt != "all" and entry.category != flt:
                continue
            ts = entry.timestamp.strftime("%H:%M:%S")
            self.log_text.insert(tk.END, f"[{ts}] ", "ts")
            self.log_text.insert(tk.END, f"{entry.category.upper():>10} ", entry.category)
            self.log_text.insert(tk.END, f"{entry.message}\n")
        self.log_text.see(tk.END)
        self.log_text.config(state=tk.DISABLED)

    def _clear_activity_log(self):
        self.activity_log.clear()
        self.log_text.config(state=tk.NORMAL)
        self.log_text.delete("1.0", tk.END)
        self.log_text.config(state=tk.DISABLED)

    def _toggle_log_autoscroll(self):
        self._log_autoscroll = not self._log_autoscroll

    def _switch_to_log_tab(self):
        for i, child in enumerate(self.notebook.tabs()):
            if str(child) == str(self.activity_frame):
                self.notebook.select(i)
                break
        self._refresh_activity_log()
        self._set_status("Showing activity log.")

    # ── Project Management ─────────────────────────────────────────

    def _new_project_dialog(self):
        dialog = tk.Toplevel(self.root)
        dialog.title("New Project")
        dialog.geometry("500x420")
        dialog.configure(bg=BG_DARK)
        dialog.resizable(False, False)
        dialog.transient(self.root)
        dialog.grab_set()

        frame = StyledFrame(dialog, mid=True)
        frame.pack(fill=tk.BOTH, expand=True, padx=16, pady=16)

        StyledLabel(frame, text="Create New Project", heading=True).pack(anchor=tk.W, pady=(0, 12))

        StyledLabel(frame, text="Project Name:").pack(anchor=tk.W)
        name_entry = tk.Entry(frame, bg=BG_LIGHT, fg=FG_PRIMARY, insertbackground=FG_PRIMARY,
                             relief=tk.FLAT, bd=0, font=("Consolas", 10))
        name_entry.pack(fill=tk.X, pady=(0, 8), ipady=4)

        StyledLabel(frame, text="Description:").pack(anchor=tk.W)
        desc_text = tk.Text(frame, height=3, bg=BG_LIGHT, fg=FG_PRIMARY, insertbackground=FG_PRIMARY,
                           relief=tk.FLAT, bd=0, font=("Consolas", 10))
        desc_text.pack(fill=tk.X, pady=(0, 8))

        StyledLabel(frame, text="Goal (what should this project achieve?):").pack(anchor=tk.W)
        goal_text = tk.Text(frame, height=4, bg=BG_LIGHT, fg=FG_PRIMARY, insertbackground=FG_PRIMARY,
                           relief=tk.FLAT, bd=0, font=("Consolas", 10))
        goal_text.pack(fill=tk.X, pady=(0, 8))

        StyledLabel(frame, text="Tags (comma-separated):").pack(anchor=tk.W)
        tags_entry = tk.Entry(frame, bg=BG_LIGHT, fg=FG_PRIMARY, insertbackground=FG_PRIMARY,
                             relief=tk.FLAT, bd=0, font=("Consolas", 10))
        tags_entry.pack(fill=tk.X, pady=(0, 12))

        btn_frame = StyledFrame(frame, mid=True)
        btn_frame.pack(fill=tk.X)

        StyledButton(btn_frame, text="Cancel", command=dialog.destroy).pack(side=tk.RIGHT, padx=4)
        StyledButton(btn_frame, text="Create Project", command=lambda: self._create_project_from_dialog(
            name_entry, desc_text, goal_text, tags_entry, dialog
        ), accent=True).pack(side=tk.RIGHT, padx=4)

    def _create_project_from_dialog(self, name_entry, desc_text, goal_text, tags_entry, dialog):
        name = name_entry.get().strip()
        if not name:
            messagebox.showwarning("Validation", "Project name is required.")
            return

        description = desc_text.get("1.0", tk.END).strip()
        goal = goal_text.get("1.0", tk.END).strip()
        tags = [t.strip() for t in tags_entry.get().split(",") if t.strip()]

        project = self.engine.create_project(name, description, goal, tags)
        dialog.destroy()
        self._refresh_project_list()
        self._select_project(project.id)
        self._set_status(f"Project '{name}' created.")

    def _delete_project(self):
        if not self.current_project:
            return
        name = self.current_project.name
        if messagebox.askyesno("Delete Project", f"Delete '{name}' and all its data?"):
            del self.engine.projects[self.current_project.id]
            self.current_project = None
            self._refresh_project_list()
            self._clear_project_view()
            self._set_status(f"Project '{name}' deleted.")

    def _on_project_select(self, event):
        selection = self.project_listbox.curselection()
        if not selection:
            return
        idx = selection[0]
        project_ids = list(self.engine.projects.keys())
        if 0 <= idx < len(project_ids):
            self._select_project(project_ids[idx])

    def _select_project(self, project_id: str):
        project = self.engine.projects.get(project_id)
        if not project:
            return
        self.current_project = project
        self._refresh_project_view()

    def _refresh_project_list(self):
        self.project_listbox.delete(0, tk.END)
        for pid, project in self.engine.projects.items():
            status_icon = {
                ProjectStatus.ACTIVE: "●",
                ProjectStatus.PAUSED: "◌",
                ProjectStatus.COMPLETED: "✓",
                ProjectStatus.ARCHIVED: "○",
            }.get(project.status, "●")
            self.project_listbox.insert(tk.END, f" {status_icon} {project.name}")

    def _refresh_project_view(self):
        if not self.current_project:
            self._clear_project_view()
            return

        p = self.current_project
        self.project_title_label.config(text=p.name)

        total = len(p.tasks)
        completed = len([t for t in p.tasks.values() if t.status == TaskStatus.COMPLETED])
        status_text = f"Status: {p.status.value.upper()} | Tasks: {completed}/{total} completed"
        self.project_status_label.config(text=status_text)

        self._refresh_task_view()
        self._refresh_chat_view()
        self._refresh_sessions_view()
        self._set_status(f"Loaded project: {p.name}")

    def _clear_project_view(self):
        self.project_title_label.config(text="No project selected")
        self.project_status_label.config(text="")
        for item in self.task_tree.get_children():
            self.task_tree.delete(item)
        self._refresh_chat_view()
        self._refresh_sessions_view()

    # ── Task View ──────────────────────────────────────────────────

    def _refresh_task_view(self):
        for item in self.task_tree.get_children():
            self.task_tree.delete(item)

        if not self.current_project:
            return

        for task in self.current_project.tasks.values():
            deps = ", ".join(task.dependencies) if task.dependencies else "—"
            self.task_tree.insert("", tk.END, iid=task.id, values=(
                task.id, task.title, task.status.value, deps, task.priority
            ))

    def _on_task_double_click(self, event):
        if not self.current_project:
            return
        selection = self.task_tree.selection()
        if not selection:
            return

        task_id = selection[0]
        task = self.current_project.tasks.get(task_id)
        if not task:
            return

        self._show_task_detail(task)

    def _show_task_detail(self, task: Task):
        for w in self.task_detail_frame.winfo_children():
            w.destroy()

        StyledLabel(self.task_detail_frame, text=f"Task: {task.title}", heading=True).pack(anchor=tk.W, pady=(8, 2), padx=8)
        StyledLabel(self.task_detail_frame, text=f"ID: {task.id} | Status: {task.status.value} | Priority: {task.priority}").pack(anchor=tk.W, padx=8)
        StyledLabel(self.task_detail_frame, text=f"Description: {task.description}").pack(anchor=tk.W, padx=8)

        if task.dependencies:
            StyledLabel(self.task_detail_frame, text=f"Depends on: {', '.join(task.dependencies)}").pack(anchor=tk.W, padx=8)
        if task.subtasks:
            StyledLabel(self.task_detail_frame, text=f"Subtasks: {', '.join(task.subtasks)}").pack(anchor=tk.W, padx=8)
        if task.assigned_session_id:
            StyledLabel(self.task_detail_frame, text=f"Session: {task.assigned_session_id}").pack(anchor=tk.W, padx=8)
        if task.result:
            StyledLabel(self.task_detail_frame, text=f"Result: {task.result[:200]}").pack(anchor=tk.W, padx=8)

        btn_frame = StyledFrame(self.task_detail_frame, light=True)
        btn_frame.pack(fill=tk.X, padx=8, pady=4)

        if task.status in (TaskStatus.PENDING, TaskStatus.FAILED):
            StyledButton(btn_frame, text="Delegate Task",
                        command=lambda: self._delegate_single_task(task.id)).pack(side=tk.LEFT, padx=2)
        if task.subtasks:
            StyledButton(btn_frame, text="Decompose Further",
                        command=lambda: self._decompose_single_task(task.id)).pack(side=tk.LEFT, padx=2)

    def _decompose_current(self):
        if not self.current_project:
            messagebox.showwarning("No Project", "Select a project first.")
            return

        if self.current_project.tasks:
            if not messagebox.askyesno("Re-decompose", "Tasks already exist. Re-decompose the goal?"):
                return

        pid = self.current_project.id
        self.activity_log.write("gui", f"Decompose Goal clicked for '{self.current_project.name}'", pid)
        self._set_status("Decomposing goal with AI...")
        self.root.update()

        def work():
            tasks = self.engine.decompose_goal(self.current_project)
            self.root.after(0, lambda: self._on_decompose_done(tasks))

        threading.Thread(target=work, daemon=True).start()

    def _on_decompose_done(self, tasks):
        self._refresh_task_view()
        self._refresh_project_view()
        self._set_status(f"Goal decomposed into {len(tasks)} tasks.")

    def _decompose_single_task(self, task_id: str):
        if not self.current_project:
            return
        task = self.current_project.tasks.get(task_id)
        if not task:
            return

        self._set_status(f"Decomposing task '{task.title}'...")
        self.root.update()

        def work():
            subtasks = self.engine.decompose_task(self.current_project, task)
            self.root.after(0, lambda: self._on_decompose_done(subtasks))

        threading.Thread(target=work, daemon=True).start()

    def _delegate_single_task(self, task_id: str):
        if not self.current_project:
            return
        task = self.current_project.tasks.get(task_id)
        if not task:
            return

        self._set_status(f"Delegating task '{task.title}' to available AI platform...")
        session_id = self.delegator.delegate_task(self.current_project, task)

        if session_id:
            self._refresh_task_view()
            self._refresh_sessions_view()
            self._set_status(f"Task '{task.title}' delegated (session: {session_id}).")
        else:
            self._set_status("Failed to delegate task.")

    def _delegate_next_tasks(self):
        if not self.current_project:
            messagebox.showwarning("No Project", "Select a project first.")
            return

        pid = self.current_project.id
        ready_tasks = self.engine.get_next_ready_tasks(self.current_project)
        if not ready_tasks:
            self.activity_log.write("gui", "No ready tasks to delegate", pid)
            messagebox.showinfo("No Ready Tasks", "No tasks are ready to delegate.")
            return

        n = min(len(ready_tasks), 3)
        self.activity_log.write("gui", f"Delegating {n} ready task(s)...", pid)
        self._set_status(f"Delegating {n} ready tasks...")

        for task in ready_tasks[:3]:
            session_id = self.delegator.delegate_task(self.current_project, task)
            self._set_status(f"Delegated '{task.title}' (session: {session_id})...")

        self._refresh_task_view()
        self._refresh_sessions_view()
        self._set_status(f"Delegated {n} tasks to available AI platform.")

    # ── Chat View ──────────────────────────────────────────────────

    def _refresh_chat_view(self):
        self.chat_display.config(state=tk.NORMAL)
        self.chat_display.delete("1.0", tk.END)

        if not self.current_project:
            self.chat_display.insert(tk.END, "Select a project. Follow the white rabbit.")
            self.chat_display.config(state=tk.DISABLED)
            return

        messages = self.current_project.messages[-100:]
        for msg in messages:
            ts = msg.timestamp.strftime("%H:%M:%S")
            self.chat_display.insert(tk.END, f"[{ts}] ", "timestamp")
            self.chat_display.insert(tk.END, f"{msg.role.upper()}: ", msg.role)
            self.chat_display.insert(tk.END, f"{msg.content}\n\n")

        self.chat_display.see(tk.END)
        self.chat_display.config(state=tk.DISABLED)

    def _send_chat_message(self):
        if not self.current_project:
            messagebox.showwarning("No Project", "Select a project first.")
            return

        text = self.chat_input.get("1.0", tk.END).strip()
        if not text:
            return

        pid = self.current_project.id
        self.activity_log.write("gui", f"AI chat: \"{text[:50]}\"", pid)

        self.chat_input.delete("1.0", tk.END)

        self.chat_display.config(state=tk.NORMAL)
        self.chat_display.insert(tk.END, f"[{datetime.now().strftime('%H:%M:%S')}] ", "timestamp")
        self.chat_display.insert(tk.END, f"USER: {text}\n\n")
        self.chat_display.see(tk.END)
        self.chat_display.config(state=tk.DISABLED)

        self._set_status("Mr. Meseeks is pondering existence...")
        self.root.update()

        def work():
            response = self.engine.ask_ai(self.current_project, text)
            self.root.after(0, lambda: self._on_chat_response(response))

        threading.Thread(target=work, daemon=True).start()

    def _on_chat_response(self, response: str):
        self.chat_display.config(state=tk.NORMAL)
        self.chat_display.insert(tk.END, f"[{datetime.now().strftime('%H:%M:%S')}] ", "timestamp")
        self.chat_display.insert(tk.END, f"ASSISTANT: {response}\n\n")
        self.chat_display.see(tk.END)
        self.chat_display.config(state=tk.DISABLED)
        self._refresh_task_view()
        self._set_status("Ready")

    def _ask_ai_dialog(self):
        if not self.current_project:
            messagebox.showwarning("No Project", "Select a project first.")
            return
        # Focus on chat tab and prompt user
        self.notebook.select(self.chat_frame)
        self.chat_input.focus_set()
        self._set_status("Free your mind. Type your message and press Enter.")

    # ── Sessions View ──────────────────────────────────────────────

    def _refresh_sessions_view(self):
        for item in self.session_tree.get_children():
            self.session_tree.delete(item)

        if not self.current_project:
            return

        for session in self.current_project.sessions.values():
            started = session.started_at.strftime("%Y-%m-%d %H:%M:%S") if session.started_at else "—"
            duration = ""
            if session.started_at and session.completed_at:
                delta = session.completed_at - session.started_at
                duration = f"{delta.seconds // 60}m {delta.seconds % 60}s"
            elif session.started_at:
                delta = datetime.now() - session.started_at
                duration = f"{delta.seconds // 60}m {delta.seconds % 60}s (running)"

            action = session.current_action or "—"
            # Show more context from recent_output when available
            if session.status == "running" and session.recent_output:
                recent = [l for l in session.recent_output[-3:] if l != action]
                if recent:
                    action = " | ".join(recent[-2:])
            if len(action) > 100:
                action = action[:97] + "..."

            self.session_tree.insert("", tk.END, iid=session.id, values=(
                session.id, session.task_id, session.status, action, started, duration
            ))

    def _on_session_select(self, event):
        self.session_log.config(state=tk.NORMAL)
        self.session_log.delete("1.0", tk.END)

        selection = self.session_tree.selection()
        if not selection or not self.current_project:
            self.session_log.config(state=tk.DISABLED)
            return

        session_id = selection[0]
        session = self.current_project.sessions.get(session_id)
        if not session:
            self.session_log.config(state=tk.DISABLED)
            return

        logs = session.log or self.delegator.get_session_log(session_id)
        for line in logs:
            self.session_log.insert(tk.END, line + "\n")

        self.session_log.see(tk.END)
        self.session_log.config(state=tk.DISABLED)

    # ── Kernal / Patch Dialogs ─────────────────────────────────────

    def _patch_kernal_dialog(self):
        """Dialog to apply a hot-patch from a JSON descriptor file."""
        dialog = tk.Toplevel(self.root)
        dialog.title("Patch Kernal")
        dialog.geometry("620x500")
        dialog.configure(bg=BG_DARK)
        dialog.resizable(True, True)
        dialog.transient(self.root)
        dialog.grab_set()

        frame = StyledFrame(dialog, mid=True)
        frame.pack(fill=tk.BOTH, expand=True, padx=12, pady=12)

        StyledLabel(frame, text="Apply a Runtime Patch", heading=True).pack(anchor=tk.W, pady=(0, 8))

        StyledLabel(frame, text="Patch JSON file (optional — you can also paste JSON below):").pack(anchor=tk.W)
        file_frame = StyledFrame(frame, mid=True)
        file_frame.pack(fill=tk.X, pady=(0, 8))
        patch_path_var = tk.StringVar()

        def browse_patch():
            from tkinter import filedialog
            path = filedialog.askopenfilename(
                title="Select Patch JSON",
                filetypes=[("Patch files", "*.patch.json *.json"), ("All files", "*.*")],
            )
            if path:
                patch_path_var.set(path)
                try:
                    with open(path, "r", encoding="utf-8") as fh:
                        patch_text.delete("1.0", tk.END)
                        patch_text.insert("1.0", fh.read())
                except Exception as e:
                    messagebox.showerror("Error", f"Could not read file:\n{e}")

        path_entry = tk.Entry(file_frame, textvariable=patch_path_var, bg=BG_LIGHT,
                              fg=FG_PRIMARY, insertbackground=FG_PRIMARY,
                              relief=tk.FLAT, bd=0, font=("Consolas", 9))
        path_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, ipady=3)
        StyledButton(file_frame, text="Browse", command=browse_patch).pack(side=tk.RIGHT, padx=(4, 0))

        StyledLabel(frame, text="Patch JSON:").pack(anchor=tk.W)
        patch_text = tk.Text(frame, height=12, bg=BG_LIGHT, fg=FG_PRIMARY,
                             insertbackground=FG_PRIMARY,
                             relief=tk.FLAT, bd=0, font=("Consolas", 9),
                             wrap=tk.NONE)
        patch_text.pack(fill=tk.BOTH, expand=True, pady=(0, 8))

        patch_text.insert("1.0", self._default_patch_template())

        log_frame = StyledFrame(frame, light=True, height=60)
        log_frame.pack(fill=tk.X, pady=(0, 8))
        log_label = StyledLabel(log_frame, text="Ready")
        log_label.pack(padx=8, pady=4)

        btn_frame = StyledFrame(frame, mid=True)
        btn_frame.pack(fill=tk.X)

        def apply_patch():
            raw = patch_text.get("1.0", tk.END).strip()
            if not raw:
                log_label.config(text="No patch data to apply")
                return
            try:
                import json
                data = json.loads(raw)
                patch = PatchDescriptor(
                    id=data.get("id", f"patch-{uuid.uuid4().hex[:8]}"),
                    module=data.get("module", "engine"),
                    version=data.get("version", "1.0.0"),
                    description=data.get("description", ""),
                    compatible_with=data.get("compatible_with", ">=0.1.0"),
                    author=data.get("author", "user"),
                    changes=[
                        PatchChange(
                            type=PatchType(c.get("type", "replace")),
                            target=c["target"],
                            code=c["code"],
                            import_lines=c.get("import_lines", []),
                        )
                        for c in data.get("changes", [])
                    ],
                )
                result = self.kernel.apply_patch(patch)
                if result.success:
                    log_label.config(text=f"PATCH APPLIED: {patch.id} — {patch.description}")
                    self._set_status(f"Patch {patch.id} applied to {patch.module}")
                else:
                    log_label.config(text=f"PATCH FAILED: {result.message}")
                    self._set_status(f"Patch failed: {result.message}")
            except Exception as exc:
                log_label.config(text=f"Error: {exc}")

        StyledButton(btn_frame, text="Apply Patch", command=apply_patch, accent=True).pack(side=tk.LEFT, padx=2)
        StyledButton(btn_frame, text="Close", command=dialog.destroy).pack(side=tk.RIGHT, padx=2)

    def _default_patch_template(self) -> str:
        return """{
  "module": "engine",
  "version": "1.0.0",
  "description": "Describe what this patch does",
  "compatible_with": ">=0.1.0",
  "author": "user",
  "changes": [
    {
      "type": "replace",
      "target": "ProjectManagerEngine.decompose_goal",
      "code": "def decompose_goal(self, project):\\n    return []"
    }
  ]
}"""

    def _show_module_status(self):
        """Show registered modules and their load state."""
        modules = self.kernel.list_modules()
        lines = ["Module Status", "=" * 40]
        for name, ver, loaded in modules:
            icon = "LOADED" if loaded else "REGISTERED"
            lines.append(f"  {name:20s} v{ver:8s} [{icon}]")
        lines.append("")
        lines.append(f"Patches applied: {len(self.kernel.get_patch_history())}")
        messagebox.showinfo("Kernal Modules", "\n".join(lines))

    def _show_patch_history(self):
        """Display the patch history log."""
        patches = self.kernel.get_patch_history()
        if not patches:
            messagebox.showinfo("Patch History", "No patches have been applied this session.")
            return
        lines = ["Patch History", "=" * 50]
        for p in patches:
            applied = p.applied_at.strftime("%H:%M:%S") if p.applied_at else "?"
            lines.append(f"  [{applied}] {p.id} -> {p.module}")
            lines.append(f"           {p.description}")
        messagebox.showinfo("Patch History", "\n".join(lines))

    def _show_ai_platforms(self):
        """Display available AI platforms for task execution."""
        info = self.delegator.get_platform_info()
        messagebox.showinfo("Available AI Platforms", info)

    # ── Helpers ────────────────────────────────────────────────────

    def _set_status(self, text: str):
        self.status_label.config(text=text)

    def _start_status_refresh(self):
        self._refresh_status_bar()
        self.root.after(1000, self._start_status_refresh)

    def _refresh_status_bar(self):
        if self.current_project:
            p = self.current_project
            total = len(p.tasks)
            completed = len([t for t in p.tasks.values() if t.status == TaskStatus.COMPLETED])
            in_progress = len([t for t in p.tasks.values() if t.status == TaskStatus.IN_PROGRESS])
            failed = len([t for t in p.tasks.values() if t.status == TaskStatus.FAILED])

            if total > 0:
                self.progress_var.set(completed / total * 100)
                self.task_stats_label.config(
                    text=f"\u2713 {completed}/{total}  \u25cf {in_progress}  \u2717 {failed}"
                )
            else:
                self.progress_var.set(0)
                self.task_stats_label.config(text="No tasks yet")

            running = len([s for s in p.sessions.values() if s.status == "running"])
            total_s = len(p.sessions)
            self.session_stats_label.config(
                text=f"Sessions: {running} active / {total_s} total"
            )

            self._update_running_session_actions()
        else:
            self.progress_var.set(0)
            self.task_stats_label.config(text="")
            self.session_stats_label.config(text="")

        self._update_opencode_status()

    def _update_running_session_actions(self):
        """Update current_action and duration for running sessions in-place every 2s."""
        if not self.current_project:
            return
        now = datetime.now()
        for item in self.session_tree.get_children():
            vals = self.session_tree.item(item, "values")
            if not vals:
                continue
            session_id = vals[0]
            session = self.current_project.sessions.get(session_id)
            if not session or session.status != "running":
                continue

            delta = now - session.started_at if session.started_at else 0
            dur = f"{delta.seconds // 60}m {delta.seconds % 60}s (running)" if session.started_at else ""

            action = session.current_action or "Working..."
            if session.recent_output:
                recent = [l for l in session.recent_output[-3:] if l != action]
                if recent:
                    action = " | ".join(recent[-2:])
            if len(action) > 100:
                action = action[:97] + "..."

            started = session.started_at.strftime("%Y-%m-%d %H:%M:%S") if session.started_at else "—"
            self.session_tree.item(item, values=(
                session.id, session.task_id, session.status, action, started, dur
            ))

        # Auto-refresh log if a running session is selected
        selection = self.session_tree.selection()
        if selection:
            self._on_session_select(None)

    def _update_opencode_status(self):
        available = check_opencode_available()
        mod_count = len(self.kernel.list_modules()) if self.kernel else 0
        patch_count = len(self.kernel.get_patch_history()) if self.kernel else 0
        mod_text = f"modules: {mod_count} | patches: {patch_count}"
        
        # Check available AI platforms
        platforms = self.delegator.get_available_platforms()
        platform_text = f"platforms: {len(platforms)}" if platforms else "platforms: 0"
        
        if available:
            self.opencode_status.config(text=f"opencode: connected | {mod_text} | {platform_text}", fg=ACCENT_GREEN)
        else:
            self.opencode_status.config(text=f"opencode: offline | {mod_text} | {platform_text}", fg=ACCENT_RED)

    def _show_opencode_notification(self):
        msg = ("opencode CLI is not installed.\n\n"
               "The built-in engine will work for basic task decomposition,\n"
               "but for full AI-powered features, install opencode.\n\n"
               "Go to Help > Install opencode CLI to install it now.")
        messagebox.showinfo("opencode Not Found", msg)

    def _install_opencode_ui(self):
        msg = ("opencode CLI is required for full AI-powered decomposition and task delegation.\n\n"
               "Your browser will open to the download page.\n"
               "Windows options: npm install -g opencode-ai, choco install opencode, "
               "or download the desktop app.\n\n"
               "After installation, restart this app.")
        messagebox.showinfo("Install opencode", msg)
        webbrowser.open("https://opencode.ai/download")

    def _show_about(self):
        version_info = "with opencode" if check_opencode_available() else "built-in engine"
        messagebox.showinfo(
            "Mr. Meseeks",
            f"Mr. Meseeks — Matrix Project Manager for opencode\n\n"
            f"Version 1.0.0 ({version_info})\n\n"
            f"\"There is no spoon.\"\n\n"
            "Decompose goals. Delegate tasks. Free your mind."
        )

    def _on_close(self):
        if self.kernel:
            self.kernel.unload_all()
        self.root.destroy()
