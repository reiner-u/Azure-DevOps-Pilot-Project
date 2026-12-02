"""The ALM Defect Converter tab: ALM defects to Azure DevOps Bugs, with their attachments, from the window.

Top left, where things are (Azure DevOps, ALM, how to sign in to each). Top right, where the Bugs go (Area and Iteration
Path), which ALM defects to take, and how. Then the two buttons -- a dry run that sends nothing, and Create -- and what
happened to each defect.

The engine is the command line's (defects.migrate through defect_runner), so a run here and a run of
migrate_defects.py do exactly the same thing. The personal access token is never saved: it stays in the window until it
closes -- unless "Remember the token" is ticked, which keeps it in Windows Credential Manager (never in a file).
"""
import os
import tkinter as tk
from dataclasses import fields
from tkinter import filedialog, messagebox, ttk

from defects import ado, credential_store

from . import defect_settings
from .defect_runner import DefectRunner, defect_details, human_bytes, outcome, run_summary
from .paths import ROOT
from .widgets import make_tree

TAB_TITLE = "ALM Defect Converter"
DRY_RUN_TEXT = "Dry run (sends nothing)"
CREATE_TEXT = "Create Bugs in Azure DevOps"
SECONDS_PER_DEFECT = 2          # measured on the pilot (1.6-2.9 s), for the warning before a long run
STORE = credential_store        # where a remembered token goes; tests put a fake here


class DefectsTab(ttk.Frame):
    def __init__(self, parent, settings_file=None, store=None):
        super().__init__(parent)
        self.settings_file = settings_file
        self.store = store or STORE
        self.runner = DefectRunner()
        self.factories = {}           # tests swap in fake ALM and ADO sessions here
        self.busy = False
        self.results = {}             # this run's results (migrate.Migrated) by ALM ID
        saved = defect_settings.load(settings_file)
        self.vars = {}
        for item in fields(defect_settings.DefectSettings):
            value = getattr(saved, item.name)
            self.vars[item.name] = tk.BooleanVar(value=value) if isinstance(value, bool) else tk.StringVar(value=value)
        token, source = ado.find_token(self.store)
        self.token = tk.StringVar(value=token or "")
        if source == ado.TOKEN_FROM_STORE:
            self.vars["remember_sign_in"].set(True)        # the box shows what is really kept
        self.token_note = tk.StringVar(value=self._token_note(source))
        self._build()
        self._poll_job = self.after(100, self.poll)

    # ----- the settings, as the boxes hold them -------------------------------------------------------------------------
    def settings(self):
        return defect_settings.DefectSettings(**{name: var.get() for name, var in self.vars.items()})

    def save(self):
        defect_settings.save(self.settings(), self.settings_file)
        if self.vars["remember_sign_in"].get():
            self._keep_token()            # a token pasted or changed since the box was ticked is kept too

    # ----- the token ------------------------------------------------------------------------------------------------
    @staticmethod
    def _token_note(source):
        where = {ado.TOKEN_FROM_ENVIRONMENT: "from ADO_PAT, for this session only",
                 ado.TOKEN_FROM_STORE: "kept in Windows Credential Manager on this computer"}.get(
                     source, "not kept anywhere, so it is forgotten when the window closes")
        return f"Token: {where}. The ALM cookie lasts about an hour."

    def _remember_changed(self):
        """Ticked: keep the token now. Unticked: remove the kept one now. The box always matches what is kept."""
        if self.vars["remember_sign_in"].get():
            if not self.token.get().strip():
                self.vars["remember_sign_in"].set(False)
                messagebox.showinfo("Nothing to remember", "Paste the token into the box first, then tick.")
                return
            self._keep_token()
        else:
            self.store.forget()
            self.token_note.set(self._token_note(
                ado.TOKEN_FROM_ENVIRONMENT if ado.token_from_environment() else None))
        defect_settings.save(self.settings(), self.settings_file)

    def _keep_token(self):
        token = self.token.get().strip()
        if not token or not self.store.available():
            return
        try:
            if self.store.load() != token:
                self.store.save(token)
            self.token_note.set(self._token_note(ado.TOKEN_FROM_STORE))
        except credential_store.CredentialStoreError as e:
            self.vars["remember_sign_in"].set(False)
            messagebox.showwarning("Not remembered", f"The token was not kept: {e}")

    # ----- layout ---------------------------------------------------------------------------------------------------------
    def _build(self):
        top = ttk.Frame(self)
        top.pack(side="top", fill="x", padx=8, pady=(8, 2))
        top.columnconfigure(0, weight=1)
        top.columnconfigure(1, weight=1)
        self._build_connection(top).grid(row=0, column=0, sticky="nsew", padx=(0, 4))
        right = ttk.Frame(top)
        right.grid(row=0, column=1, sticky="nsew", padx=(4, 0))
        self._build_destination(right).pack(fill="x")
        self._build_selection(right).pack(fill="x", pady=(4, 0))
        self._build_options(right).pack(fill="x", pady=(4, 0))
        self._build_actions()
        self._build_results()

    def _entry_row(self, frame, row, label, name, width=34, show=None):
        ttk.Label(frame, text=label).grid(row=row, column=0, sticky="w", padx=6, pady=2)
        entry = ttk.Entry(frame, textvariable=self.vars[name] if name else self.token, width=width, show=show)
        entry.grid(row=row, column=1, sticky="ew", padx=6, pady=2)
        return entry

    def _build_connection(self, parent):
        frame = ttk.LabelFrame(parent, text="1. Where things are")
        frame.columnconfigure(1, weight=1)
        self._entry_row(frame, 0, "ADO organisation URL", "ado_url")
        self._entry_row(frame, 1, "ADO project", "ado_project")
        self._entry_row(frame, 2, "ADO field for the ALM ID", "alm_id_field")
        self._entry_row(frame, 3, "ALM server URL", "alm_url")
        ttk.Label(frame, text="ALM domain / project").grid(row=4, column=0, sticky="w", padx=6, pady=2)
        pair = ttk.Frame(frame)
        pair.grid(row=4, column=1, sticky="ew", padx=6, pady=2)
        pair.columnconfigure(0, weight=1)
        pair.columnconfigure(1, weight=2)
        ttk.Entry(pair, textvariable=self.vars["alm_domain"], width=10).grid(row=0, column=0, sticky="ew", padx=(0, 4))
        ttk.Entry(pair, textvariable=self.vars["alm_project"], width=22).grid(row=0, column=1, sticky="ew")
        ttk.Label(frame, text="ALM cookie file").grid(row=5, column=0, sticky="w", padx=6, pady=2)
        cookie = ttk.Frame(frame)
        cookie.grid(row=5, column=1, sticky="ew", padx=6, pady=2)
        cookie.columnconfigure(0, weight=1)
        ttk.Entry(cookie, textvariable=self.vars["cookie_file"]).grid(row=0, column=0, sticky="ew")
        ttk.Button(cookie, text="Browse...", command=self._browse_cookie).grid(row=0, column=1, padx=(4, 0))
        self.token_entry = self._entry_row(frame, 6, "ADO personal access token", None, show="•")
        self.remember = ttk.Checkbutton(frame, text="Remember the token on this computer",
                                        variable=self.vars["remember_sign_in"], command=self._remember_changed)
        self.remember.grid(row=7, column=1, sticky="w", padx=6, pady=(0, 2))
        if not self.store.available():
            self.remember.state(["disabled"])        # only Windows has a Credential Manager to keep it in
        # wrapped: one long line here once made the whole window wider than the laptop screen it opens on
        ttk.Label(frame, textvariable=self.token_note, foreground="#555", wraplength=380).grid(
            row=8, column=0, columnspan=2, sticky="w", padx=6, pady=(0, 4))
        return frame

    def _path_row(self, frame, row, label, name):
        ttk.Label(frame, text=label).grid(row=row, column=0, sticky="w", padx=6, pady=2)
        box = ttk.Frame(frame)
        box.grid(row=row, column=1, sticky="ew", padx=6, pady=2)
        box.columnconfigure(1, weight=1)
        root = ttk.Label(box, relief="sunken", padding=(6, 1))
        root.grid(row=0, column=0, sticky="ns")
        ttk.Entry(box, textvariable=self.vars[name]).grid(row=0, column=1, sticky="ew")
        return root

    def _build_destination(self, parent):
        frame = ttk.LabelFrame(parent, text="2. Where the Bugs go (must already exist in ADO)")
        frame.columnconfigure(1, weight=1)
        self.roots = [self._path_row(frame, 0, "Area Path", "area_rest"),
                      self._path_row(frame, 1, "Iteration Path", "iteration_rest")]
        ttk.Label(frame, text="Iteration blank = the project's root iteration.",
                  foreground="#555").grid(row=2, column=0, columnspan=2, sticky="w", padx=6, pady=(0, 4))
        self.vars["ado_project"].trace_add("write", lambda *_: self._show_roots())
        self._show_roots()
        return frame

    def _show_roots(self):
        """The fixed first part of both paths is the ADO project's name, so it follows the project box."""
        for label in self.roots:
            label.config(text=self.settings().root + " \\")

    def _build_selection(self, parent):
        frame = ttk.LabelFrame(parent, text="3. Which ALM defects (all boxes are optional; they narrow the search)")
        for column in (1, 3):
            frame.columnconfigure(column, weight=1)
        ttk.Label(frame, text="Status").grid(row=0, column=0, sticky="w", padx=6, pady=2)
        ttk.Combobox(frame, textvariable=self.vars["status"], values=defect_settings.ALM_STATUSES,
                     width=16).grid(row=0, column=1, sticky="ew", padx=6, pady=2)
        ttk.Label(frame, text="Module").grid(row=0, column=2, sticky="w", padx=6, pady=2)
        ttk.Entry(frame, textvariable=self.vars["module"], width=16).grid(row=0, column=3, sticky="ew", padx=6, pady=2)
        ttk.Label(frame, text="Defect IDs").grid(row=1, column=0, sticky="w", padx=6, pady=2)
        ttk.Entry(frame, textvariable=self.vars["defect_ids"]).grid(row=1, column=1, sticky="ew", padx=6, pady=2)
        ttk.Label(frame, text="How many").grid(row=1, column=2, sticky="w", padx=6, pady=2)
        ttk.Spinbox(frame, textvariable=self.vars["limit"], from_=1, to=100000, width=8).grid(
            row=1, column=3, sticky="w", padx=6, pady=2)
        ttk.Label(frame, text="ALM query").grid(row=2, column=0, sticky="w", padx=6, pady=2)
        ttk.Entry(frame, textvariable=self.vars["query"]).grid(row=2, column=1, columnspan=3, sticky="ew", padx=6, pady=2)
        return frame

    def _build_options(self, parent):
        frame = ttk.LabelFrame(parent, text="4. Options")
        ttk.Checkbutton(frame, text="Comments to the Discussion (one per ALM comment)",
                        variable=self.vars["comments_to_discussion"]).pack(side="left", padx=6, pady=2)
        ttk.Checkbutton(frame, text="Bring the attachments", variable=self.vars["with_attachments"]).pack(
            side="left", padx=6, pady=2)
        return frame

    def _build_actions(self):
        bar = ttk.Frame(self)
        bar.pack(side="top", fill="x", padx=8, pady=4)
        self.buttons = []
        for text, create in ((DRY_RUN_TEXT, False), (CREATE_TEXT, True)):
            button = ttk.Button(bar, text=text, command=lambda c=create: self.start(c))
            button.pack(side="left", padx=3)
            self.buttons.append(button)
        self.progress = ttk.Progressbar(bar, length=160)
        self.progress.pack(side="left", padx=10)
        self.status = ttk.Label(bar, text="Ready. A dry run first is a good idea.")
        self.status.pack(side="left", padx=4)

    def _build_results(self):
        table = ttk.LabelFrame(self, text="5. What happened to each defect (click one for everything written to its Bug)")
        table.pack(fill="both", expand=True, padx=8, pady=2)
        self.tree = make_tree(table, ("alm", "result", "item", "files", "comments", "size"),
                              ("ALM ID", "Result", "Work item", "Files", "Comments", "Size"),
                              (80, 200, 90, 60, 80, 90), height=5)
        self.tree.tag_configure("bad", background="#f8cfcf")
        self.tree.tag_configure("skip", background="#fff3c4")
        self.tree.bind("<<TreeviewSelect>>", lambda _event: self.show_selected())
        box = ttk.LabelFrame(self, text="6. Details")
        box.pack(fill="both", expand=True, padx=8, pady=(2, 8))
        self.details = tk.Text(box, height=4, wrap="word", state="disabled", font=("Segoe UI", 9))
        scrollbar = ttk.Scrollbar(box, command=self.details.yview)
        self.details.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        self.details.pack(fill="both", expand=True, padx=4, pady=4)

    def _browse_cookie(self):
        current = self.vars["cookie_file"].get()
        path = filedialog.askopenfilename(title="The file holding the ALM Cookie header",
                                          initialdir=os.path.dirname(current) if current else ROOT,
                                          filetypes=(("Text files", "*.txt"), ("All files", "*.*")))
        if path:
            self.vars["cookie_file"].set(os.path.normpath(path))
            self.save()

    # ----- small things -------------------------------------------------------------------------------------------------
    def set_status(self, text):
        self.status.config(text=text)

    def show_details(self, text):
        self.details.config(state="normal")
        self.details.delete("1.0", "end")
        self.details.insert("1.0", text)
        self.details.config(state="disabled")

    def show_selected(self):
        selection = self.tree.selection()
        if selection and selection[0] in self.results:
            self.show_details(defect_details(self.results[selection[0]]))

    def destroy(self):
        if getattr(self, "_poll_job", None) is not None:
            self.after_cancel(self._poll_job)
            self._poll_job = None
        super().destroy()

    # ----- running ------------------------------------------------------------------------------------------------------
    def confirm_create(self, settings):
        """The last chance to stop before work items appear in Azure DevOps."""
        limit = settings.limit_number()
        lines = [f"Create up to {limit} Bug(s) in {settings.ado_project}?", "",
                 f"Area Path:  {settings.area_path()}",
                 f"Iteration:  {settings.iteration_path() or '(project root)'}",
                 f"ALM search:  {settings.alm_query() or '(every defect)'}",
                 f"Comments:  {'to the Discussion' if settings.comments_to_discussion else 'in System Info'}",
                 f"Attachments:  {'yes' if settings.with_attachments else 'no'}", "",
                 "Defects already in Azure DevOps (by ALM ID) are skipped. Bugs cannot be removed from here: "
                 "they would have to be deleted in Azure DevOps."]
        minutes = limit * SECONDS_PER_DEFECT / 60
        if minutes > 30:
            lines += ["", f"At about {SECONDS_PER_DEFECT} seconds a defect this could take {minutes:.0f} minutes, and "
                          f"the ALM cookie lasts about an hour."]
        return messagebox.askyesno("Create Bugs in Azure DevOps", "\n".join(lines), icon="warning")

    def start(self, create, confirm=True):
        if self.busy:
            return
        settings = self.settings()
        problems = settings.problems(create, self.token.get())
        if problems:
            messagebox.showinfo("Not ready yet", "\n\n".join(problems))
            return
        if create and confirm and not self.confirm_create(settings):
            return
        self.save()
        self.busy = True
        for button in self.buttons:
            button.state(["disabled"])
        self.tree.delete(*self.tree.get_children())
        self.results = {}
        self.show_details("")
        self.progress.configure(value=0, maximum=1)
        self.set_status("Asking ALM..." if not create else "Checking the paths, then asking ALM...")
        self.runner.start(settings, self.token.get(), create, **self.factories)

    def poll(self):
        """Handle what the background thread has reported (every 100 ms)."""
        for message in self.runner.pending():
            kind = message[0]
            if kind == "found":
                _, count, warnings = message
                self.progress.configure(maximum=max(count, 1))
                self.set_status(f"{count} defect(s) found. Working..." if count else "No defects matched.")
                if warnings:
                    self.show_details("Before you create anything:\n\n" + "\n\n".join(warnings))
            elif kind == "defect":
                _, index, _count, result = message
                self.add_result(result)
                self.progress.configure(value=index)
            elif kind == "done":
                _, _results, summary, create = message
                self._end_run(run_summary(summary, create))
            elif kind == "stopped":
                self._end_run("Stopped.")
                messagebox.showwarning("Stopped", message[1])
            else:
                self._end_run("Stopped by an error.")
                messagebox.showerror("Something went wrong", message[1][-1500:])
        self._poll_job = self.after(100, self.poll)

    def add_result(self, result):
        self.results[result.alm_id] = result
        tag = ("bad",) if result.failed or result.comment_error else (("skip",) if result.skipped else ())
        self.tree.insert("", "end", iid=result.alm_id, tags=tag, values=(
            result.alm_id, outcome(result), result.work_item_id or "", result.files or "",
            result.comments or "", human_bytes(result.bytes) if result.bytes else ""))

    def _end_run(self, status):
        self.busy = False
        for button in self.buttons:
            button.state(["!disabled"])
        self.set_status(status)
