"""The Upload to ADO window: a reviewed import workbook, a sheet (or every sheet), a test plan and a suite, then a check
and the upload itself.

It sends the workbook as it stands -- whatever the reviewer fixed in Excel goes with it -- so it assumes the review has
been done. Test cases already uploaded are recognised and skipped, so running it twice is safe.
"""
import os
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

from uploader import workbook

from . import upload_runner
from .widgets import make_tree

EVERY_SHEET = "Every sheet, each into a new suite named after it"


def import_workbooks(folder):
    """The import workbooks in a folder, newest first (Excel's ~$ lock files left out)."""
    try:
        names = [n for n in os.listdir(folder) if n.lower().endswith(".xlsx") and not n.startswith("~$")]
    except OSError:
        return []
    return sorted(names, key=lambda n: os.path.getmtime(os.path.join(folder, n)), reverse=True)


class UploadDialog(tk.Toplevel):
    def __init__(self, parent, imports_dir, connection, token, preselect=None, runner=None):
        super().__init__(parent)
        self.title(f"Upload to Azure DevOps ({connection.ado_project})")
        self.geometry("960x620")
        self.minsize(760, 480)
        self.imports_dir = imports_dir
        self.runner = runner or upload_runner.UploadRunner(connection, token)
        self.plans, self.suites, self.sheets = [], [], []
        self.results = {}
        self.remembered = upload_runner.remembered()
        self.workbook = tk.StringVar()
        self.sheet = tk.StringVar()
        self.plan = tk.StringVar()
        self.suite = tk.StringVar()
        self._build()
        names = import_workbooks(imports_dir)
        self.workbook_box.configure(values=names)
        if preselect and preselect in names:
            self.workbook.set(preselect)
        elif names:
            self.workbook.set(names[0])
        self._workbook_chosen()
        self.set_status("Asking Azure DevOps for your test plans...")
        self.runner.load_plans()
        self._poll_job = self.after(100, self.poll)
        self.protocol("WM_DELETE_WINDOW", self.close)

    # ----- layout -----------------------------------------------------------------------------------------------------
    def _build(self):
        form = ttk.LabelFrame(self, text="What goes where")
        form.pack(fill="x", padx=8, pady=(8, 4))
        form.columnconfigure(1, weight=1)
        ttk.Label(form, text="Workbook").grid(row=0, column=0, sticky="w", padx=6, pady=3)
        self.workbook_box = ttk.Combobox(form, textvariable=self.workbook, state="readonly")
        self.workbook_box.grid(row=0, column=1, sticky="ew", padx=6, pady=3)
        self.workbook_box.bind("<<ComboboxSelected>>", lambda _e: self._workbook_chosen())
        ttk.Button(form, text="Browse...", command=self._browse).grid(row=0, column=2, padx=6)
        ttk.Label(form, text="Sheet").grid(row=1, column=0, sticky="w", padx=6, pady=3)
        self.sheet_box = ttk.Combobox(form, textvariable=self.sheet, state="readonly")
        self.sheet_box.grid(row=1, column=1, sticky="ew", padx=6, pady=3)
        self.sheet_box.bind("<<ComboboxSelected>>", lambda _e: self._sheet_chosen())
        ttk.Label(form, text="Test plan").grid(row=2, column=0, sticky="w", padx=6, pady=3)
        self.plan_box = ttk.Combobox(form, textvariable=self.plan, state="readonly")
        self.plan_box.grid(row=2, column=1, sticky="ew", padx=6, pady=3)
        self.plan_box.bind("<<ComboboxSelected>>", lambda _e: self._plan_chosen())
        self.suite_label = ttk.Label(form, text="Suite")
        self.suite_label.grid(row=3, column=0, sticky="w", padx=6, pady=3)
        self.suite_box = ttk.Combobox(form, textvariable=self.suite, state="readonly")
        self.suite_box.grid(row=3, column=1, sticky="ew", padx=6, pady=3)
        self.new_suite_button = ttk.Button(form, text="New suite...", command=self._new_suite)
        self.new_suite_button.grid(row=3, column=2, padx=6)
        ttk.Label(form, text="The workbook is sent as it is, so read its review notes first. Test cases already "
                             "uploaded are recognised and skipped. Each case is read back and compared afterwards.",
                  foreground="#555", wraplength=820).grid(row=4, column=0, columnspan=3, sticky="w", padx=6, pady=(2, 4))

        bar = ttk.Frame(self)
        bar.pack(fill="x", padx=8, pady=2)
        self.check_button = ttk.Button(bar, text="Check (dry run, sends nothing)", command=lambda: self.start(False))
        self.check_button.pack(side="left", padx=3)
        self.upload_button = ttk.Button(bar, text="Upload", command=lambda: self.start(True))
        self.upload_button.pack(side="left", padx=3)
        self.progress = ttk.Progressbar(bar, length=160)
        self.progress.pack(side="left", padx=10)
        self.status = ttk.Label(bar, text="")
        self.status.pack(side="left", padx=4)
        ttk.Button(bar, text="Close", command=self.close).pack(side="right", padx=3)

        table = ttk.LabelFrame(self, text="Each test case (click one for its notes)")
        table.pack(fill="both", expand=True, padx=8, pady=2)
        self.tree = make_tree(table, ("sheet", "row", "title", "result", "item"),
                              ("Sheet", "Row", "Title", "Result", "Work item"), (120, 50, 400, 220, 80), height=8)
        self.tree.tag_configure("bad", background="#f8cfcf")
        self.tree.tag_configure("skip", background="#fff3c4")
        self.tree.bind("<<TreeviewSelect>>", lambda _e: self._show_selected())
        box = ttk.LabelFrame(self, text="Details")
        box.pack(fill="both", padx=8, pady=(2, 8))
        self.details = tk.Text(box, height=4, wrap="word", state="disabled", font=("Segoe UI", 9))
        self.details.pack(fill="both", expand=True, padx=4, pady=4)
        self._buttons_ready()

    # ----- choices ----------------------------------------------------------------------------------------------------
    def path(self):
        name = self.workbook.get()
        return name if os.path.isabs(name) else os.path.join(self.imports_dir, name)

    def _browse(self):
        path = filedialog.askopenfilename(parent=self, title="A reviewed import workbook", initialdir=self.imports_dir,
                                          filetypes=(("Excel workbooks", "*.xlsx"),))
        if path:
            self.workbook.set(os.path.normpath(path))
            self._workbook_chosen()

    def _workbook_chosen(self):
        self.sheets = []
        if self.workbook.get():
            try:
                self.sheets = workbook.import_sheets(self.path())
            except workbook.WorkbookError as e:
                messagebox.showwarning("Cannot read the workbook", str(e), parent=self)
        labels = [f"{name}  ({count} test cases)" for name, count in self.sheets]
        if len(self.sheets) > 1:
            labels.append(f"{EVERY_SHEET}  ({len(self.sheets)} sheets)")
        self.sheet_box.configure(values=labels)
        self.sheet.set(labels[0] if labels else "")
        self._sheet_chosen()

    def every_sheet(self):
        return self.sheet.get().startswith(EVERY_SHEET)

    def chosen_sheets(self):
        if self.every_sheet():
            return [name for name, _count in self.sheets]
        index = self.sheet_box.current()
        return [self.sheets[index][0]] if 0 <= index < len(self.sheets) else []

    def _sheet_chosen(self):
        self.suite_label.configure(text="Under suite" if self.every_sheet() else "Suite")
        self._buttons_ready()

    def plan_id(self):
        index = self.plan_box.current()
        return self.plans[index][0] if 0 <= index < len(self.plans) else None

    def suite_id(self):
        index = self.suite_box.current()
        return self.suites[index][0] if 0 <= index < len(self.suites) else None

    def _plan_chosen(self):
        self.suites = []
        self.suite_box.configure(values=[])
        self.suite.set("")
        if self.plan_id():
            self.set_status("Asking for the plan's suites...")
            self.runner.load_suites(self.plan_id())
        self._buttons_ready()

    def _new_suite(self):
        if not (self.plan_id() and self.suite_id()):
            messagebox.showinfo("Choose where", "Choose the plan and the suite to put the new suite under.", parent=self)
            return
        name = simpledialog.askstring("New suite", f"Name of the new static suite under {self.suite.get().strip()!r}:",
                                      parent=self)
        if name and name.strip():
            self.set_status("Making the suite...")
            self.pending_suite_name = name.strip()
            self.runner.make_suite(self.plan_id(), self.suite_id(), name.strip())

    def _buttons_ready(self):
        ready = bool(self.chosen_sheets() and self.plan_id() and self.suite_id()) and not self.runner.busy
        for button in (self.check_button, self.upload_button):
            button.state(["!disabled"] if ready else ["disabled"])
        self.new_suite_button.state(["!disabled"] if self.plan_id() and not self.runner.busy else ["disabled"])

    # ----- running ----------------------------------------------------------------------------------------------------
    def confirm(self, sheets):
        cases = sum(count for name, count in self.sheets if name in sheets)
        where = (f"{len(sheets)} new suites (one per sheet) under {self.suite.get().strip()!r}" if self.every_sheet()
                 else f"suite {self.suite.get().strip()!r}")
        return messagebox.askyesno(
            "Upload to Azure DevOps",
            f"Create up to {cases} test case(s) from {os.path.basename(self.path())} in {where}, plan "
            f"{self.plan.get()!r}?\n\nTest cases already uploaded are skipped. Test cases can only be removed in Azure "
            f"DevOps itself.", icon="warning", parent=self)

    def start(self, create):
        sheets = self.chosen_sheets()
        if self.runner.busy or not sheets or not self.plan_id() or not self.suite_id():
            return
        if create and not self.confirm(sheets):
            return
        upload_runner.remember(plan=self.plan_id(), suite=self.suite_id())
        self.tree.delete(*self.tree.get_children())
        self.results = {}
        self.show_details("")
        self.progress.configure(value=0, maximum=1)
        self.set_status("Checking..." if not create else "Uploading...")
        self.runner.upload(self.path(), sheets, self.plan_id(), self.suite_id(), create, self.every_sheet())
        self._buttons_ready()

    def poll(self):
        for message in self.runner.pending():
            kind = message[0]
            if kind == "plans":
                self._plans_arrived(message[1])
            elif kind == "suites":
                self._suites_arrived(message[1], message[2])
            elif kind == "suite made":
                self.remembered["suite"] = message[2]
                self.set_status(f"Suite {message[2]} made.")
            elif kind == "case":
                _, sheet, i, n, result = message
                self._add_result(sheet, result)
                self.progress.configure(maximum=n, value=i)
            elif kind == "sheet":
                run = message[1]
                if run.problems:
                    messagebox.showwarning("Stopped before anything was sent", "\n\n".join(run.problems), parent=self)
                if run.notes:
                    self.show_details("\n".join(f"Note: {n}" for n in dict.fromkeys(run.notes)))
                self.set_status(run.summary())
            elif kind == "done":
                self.summarise(message[1])
            elif kind == "problem":
                self.set_status("Azure DevOps said no.")
                messagebox.showwarning("Azure DevOps said no", message[1], parent=self)
            else:
                self.set_status("Stopped by an error.")
                messagebox.showerror("Something went wrong", message[1][-1500:], parent=self)
        self._buttons_ready()
        self._poll_job = self.after(100, self.poll)

    def _plans_arrived(self, plans):
        self.plans = plans
        self.plan_box.configure(values=[name for _id, name in plans])
        wanted = self.remembered.get("plan")
        index = next((i for i, (plan_id, _n) in enumerate(plans) if plan_id == wanted), None)
        if index is not None:
            self.plan_box.current(index)
            self._plan_chosen()
        else:
            self.set_status(f"{len(plans)} test plans. Choose one.")

    def _suites_arrived(self, plan_id, suites):
        if plan_id != self.plan_id():
            return
        self.suites = suites
        self.suite_box.configure(values=["    " * depth + name for _id, name, depth, _parent in suites])
        wanted = self.remembered.get("suite")
        index = next((i for i, s in enumerate(suites) if s[0] == wanted), None)
        if index is not None:
            self.suite_box.current(index)
        self.set_status(f"{len(suites)} suites in this plan.")

    def _add_result(self, sheet, result):
        iid = f"{sheet}|{result.row}"
        self.results[iid] = (sheet, result)
        tag = ("bad",) if result.failed else (("skip",) if result.status.startswith(("already", "skipped")) else ())
        self.tree.insert("", "end", iid=iid, tags=tag, values=(sheet, result.row, result.title[:90], result.status[:60],
                                                               result.work_item_id or ""))
        self.tree.see(iid)

    def summarise(self, create):
        rows = [r for _s, r in self.results.values()]
        failed = sum(1 for r in rows if r.failed)
        done = sum(1 for r in rows if r.status == ("created" if create else "would create"))
        already = sum(1 for r in rows if r.status.startswith("already"))
        verb = "created and read back" if create else "would be created"
        text = f"{'' if create else 'Dry run: '}{done} {verb}, {already} already in Azure DevOps"
        text += f", {failed} FAILED or read back differently (red rows)." if failed else "."
        self.set_status(text)

    def _show_selected(self):
        selection = self.tree.selection()
        if not selection or selection[0] not in self.results:
            return
        sheet, r = self.results[selection[0]]
        lines = [f"{sheet}, row {r.row}: {r.title}", f"Result: {r.status}"]
        if r.work_item_id:
            lines.append(f"Work item: {r.work_item_id}")
        if r.pictures:
            lines.append(f"Pictures: {r.pictures}")
        lines += [f"Read back differently: {m}" for m in r.mismatches] + [f"Note: {n}" for n in r.notes]
        self.show_details("\n".join(lines))

    # ----- small things -------------------------------------------------------------------------------------------------
    def set_status(self, text):
        self.status.config(text=text)

    def show_details(self, text):
        self.details.config(state="normal")
        self.details.delete("1.0", "end")
        self.details.insert("1.0", text)
        self.details.config(state="disabled")

    def close(self):
        if self.runner.busy and not messagebox.askyesno(
                "Still working", "An upload is running. Closing stops it part-way; test cases already made stay in Azure "
                                 "DevOps, and uploading again skips them. Close anyway?", parent=self):
            return
        self.destroy()

    def destroy(self):
        if getattr(self, "_poll_job", None) is not None:
            self.after_cancel(self._poll_job)
            self._poll_job = None
        super().destroy()
