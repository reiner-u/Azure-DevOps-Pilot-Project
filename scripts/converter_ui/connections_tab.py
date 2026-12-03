"""The Connections tab: where Azure DevOps and ALM are, and the sign-ins for both, in one place.

Everything that talks to a server reads from here: the ALM Defect Converter tab and the Upload to ADO button. Changes
take effect when Save is clicked, the way a settings page works; until then the line at the bottom says there are
unsaved changes, and Discard changes puts the boxes back. Save always says what it did, so nobody has to wonder whether
a token was kept.

The token goes to Windows Credential Manager on Save (never to a file). On a computer without one it is kept for this
session only, and the tab says so.
"""
import os
import queue
import threading
import time
import tkinter as tk
from dataclasses import fields
from tkinter import filedialog, messagebox, ttk

from defects import ado, credential_store

from . import connection_checks, connection_settings
from .paths import ROOT

TAB_TITLE = "Connections"
STORE = credential_store        # where the token goes; tests put a fake here
MARKS = {True: "OK  ", False: "NO  ", None: "    "}


class ConnectionsTab(ttk.Frame):
    def __init__(self, parent, settings_file=None, store=None, on_change=None):
        super().__init__(parent)
        self.settings_file = settings_file
        self.store = store or STORE
        self.on_change = on_change or (lambda: None)
        self.saved = connection_settings.load(settings_file)
        self.saved_token = self._stored_token()
        self.session_token = None          # Save on a computer with no Credential Manager keeps it here, for this session
        self.checks = queue.Queue()
        self.vars = {item.name: tk.StringVar(value=getattr(self.saved, item.name))
                     for item in fields(connection_settings.ConnectionSettings)}
        self.token = tk.StringVar(value=self.saved_token or "")
        self.show_token = tk.BooleanVar(value=False)
        self.state_text = tk.StringVar()
        self.token_text = tk.StringVar()
        self._build()
        for var in list(self.vars.values()) + [self.token]:
            var.trace_add("write", lambda *_: self._refresh())
        self._refresh()
        self._poll_job = self.after(150, self._poll)

    # ----- what everything else reads -----------------------------------------------------------------------------------
    def active_token(self):
        """The token runs use: ADO_PAT when set (a choice made for this session), else the saved one."""
        return ado.token_from_environment() or self.saved_token or self.session_token

    def token_source(self):
        if ado.token_from_environment():
            return ado.TOKEN_FROM_ENVIRONMENT
        if self.saved_token:
            return ado.TOKEN_FROM_STORE
        return "session" if self.session_token else None

    def committed(self):
        """The saved settings (not whatever is half-typed in the boxes) and the token in use."""
        return connection_settings.ConnectionSettings(**vars(self.saved)), self.active_token()

    def boxes(self):
        return connection_settings.ConnectionSettings(**{name: var.get().strip() for name, var in self.vars.items()})

    def dirty(self):
        token_now = self.token.get().strip()
        return self.boxes() != self.saved or token_now != (self.saved_token or self.session_token or "")

    # ----- save, discard, remove -----------------------------------------------------------------------------------------
    def save(self):
        """Make what is saved match the boxes, and say what happened. Returns True when everything was saved."""
        new = self.boxes()
        try:
            connection_settings.save(new, self.settings_file)
        except OSError as e:
            messagebox.showerror("Not saved", f"The settings could not be written: {e}")
            return False
        self.saved = new
        token = self.token.get().strip()
        kept_now = self.saved_token or self.session_token or ""
        if token != kept_now:
            if not token:
                if not self._remove_kept_token(ask=True):
                    self.token.set(kept_now)
            elif self.store.available():
                try:
                    self.store.save(token)
                    self.saved_token, self.session_token = token, None
                except credential_store.CredentialStoreError as e:
                    messagebox.showwarning("Token not saved", f"Windows did not keep the token: {e}\n\nIt will be "
                                                              f"used until the tool closes.")
                    self.session_token = token
            else:
                self.session_token = token
        self._refresh(saved_at=time.strftime("%H:%M"))
        self.on_change()
        return True

    def discard(self):
        for name, var in self.vars.items():
            var.set(getattr(self.saved, name))
        self.token.set(self.saved_token or self.session_token or "")
        self._refresh()

    def remove_token(self):
        if self._remove_kept_token(ask=True):
            self.token.set("")
            self._refresh(saved_at=time.strftime("%H:%M"))
            self.on_change()

    def _remove_kept_token(self, ask):
        if ask and not messagebox.askyesno("Remove the saved token?",
                                           "Remove the token from this computer? Uploads and defect migrations will "
                                           "need a new one. (It stays valid in Azure DevOps until you revoke it there.)"):
            return False
        try:
            self.store.forget()
        except Exception:
            pass
        self.saved_token, self.session_token = None, None
        return True

    def _stored_token(self):
        try:
            return self.store.load() if self.store.available() else None
        except Exception:
            return None

    def ask_to_save(self, doing):
        """Before a run: unsaved changes are saved, thrown away or the run is called off. True = carry on."""
        if not self.dirty():
            return True
        answer = messagebox.askyesnocancel("Unsaved connection changes",
                                           f"The Connections tab has changes that are not saved. Save them before "
                                           f"{doing}?\n\nYes: save and carry on. No: carry on with what was saved. "
                                           f"Cancel: stop.")
        if answer is None:
            return False
        if answer:
            return self.save()
        self.discard()
        return True

    # ----- what the tab says --------------------------------------------------------------------------------------------
    def _refresh(self, saved_at=None):
        source = self.token_source()
        self.token_text.set({
            ado.TOKEN_FROM_ENVIRONMENT: "Token in use: from ADO_PAT, for this session. It overrides the saved one.",
            ado.TOKEN_FROM_STORE: "Token: saved in Windows Credential Manager on this computer.",
            "session": "Token: kept until the tool closes (this computer has no Credential Manager to save it in).",
        }.get(source, "Token: none saved. Uploads and defect migrations need one."))
        if self.dirty():
            self.state_text.set("Unsaved changes. Save to use them, or Discard changes.")
            self.state_label.configure(foreground="#a35200")
        elif saved_at:
            self.state_text.set(f"Saved at {saved_at}.")
            self.state_label.configure(foreground="#1d6b2a")
        else:
            self.state_text.set("All changes saved.")
            self.state_label.configure(foreground="#555")
        dirty = self.dirty()
        self.save_button.state(["!disabled"] if dirty else ["disabled"])
        self.discard_button.state(["!disabled"] if dirty else ["disabled"])
        self.remove_button.state(["!disabled"] if self.saved_token or self.session_token else ["disabled"])

    # ----- layout ---------------------------------------------------------------------------------------------------------
    def _row(self, frame, row, label, name, show=None):
        ttk.Label(frame, text=label).grid(row=row, column=0, sticky="w", padx=6, pady=3)
        entry = ttk.Entry(frame, textvariable=self.vars[name] if name else self.token, show=show, width=60)
        entry.grid(row=row, column=1, sticky="ew", padx=6, pady=3)
        return entry

    def _build(self):
        body = ttk.Frame(self)
        body.pack(side="top", fill="x", padx=8, pady=(8, 2))
        body.columnconfigure(0, weight=1)
        devops = ttk.LabelFrame(body, text="Azure DevOps (the upload and the defect migration)")
        devops.grid(row=0, column=0, sticky="ew")
        devops.columnconfigure(1, weight=1)
        self._row(devops, 0, "Organisation URL", "ado_url")
        self._row(devops, 1, "Project", "ado_project")
        self.token_entry = self._row(devops, 2, "Personal access token", None, show="•")
        ttk.Checkbutton(devops, text="Show", variable=self.show_token,
                        command=lambda: self.token_entry.configure(show="" if self.show_token.get() else "•")).grid(
            row=2, column=2, padx=(0, 6))
        ttk.Label(devops, textvariable=self.token_text, foreground="#555").grid(
            row=3, column=1, columnspan=2, sticky="w", padx=6)
        ttk.Label(devops, text="The token needs Work Items (Read & write) and, to upload test cases, Test Management "
                               "(Read & write).", foreground="#555", wraplength=640).grid(
            row=4, column=1, columnspan=2, sticky="w", padx=6, pady=(0, 4))

        almf = ttk.LabelFrame(body, text="ALM (the defect migration only)")
        almf.grid(row=1, column=0, sticky="ew", pady=(6, 0))
        almf.columnconfigure(1, weight=1)
        self._row(almf, 0, "Server URL", "alm_url")
        ttk.Label(almf, text="Domain / project").grid(row=1, column=0, sticky="w", padx=6, pady=3)
        pair = ttk.Frame(almf)
        pair.grid(row=1, column=1, sticky="ew", padx=6, pady=3)
        pair.columnconfigure(1, weight=1)
        ttk.Entry(pair, textvariable=self.vars["alm_domain"], width=14).grid(row=0, column=0, padx=(0, 4))
        ttk.Entry(pair, textvariable=self.vars["alm_project"]).grid(row=0, column=1, sticky="ew")
        ttk.Label(almf, text="Cookie file").grid(row=2, column=0, sticky="w", padx=6, pady=3)
        cookie = ttk.Frame(almf)
        cookie.grid(row=2, column=1, sticky="ew", padx=6, pady=3)
        cookie.columnconfigure(0, weight=1)
        ttk.Entry(cookie, textvariable=self.vars["cookie_file"]).grid(row=0, column=0, sticky="ew")
        ttk.Button(cookie, text="Browse...", command=self._browse_cookie).grid(row=0, column=1, padx=(4, 0))
        ttk.Label(almf, text="The cookie is a signed-in browser session and lasts about an hour. An ALM API key will "
                             "replace it once one is issued.", foreground="#555", wraplength=640).grid(
            row=3, column=1, sticky="w", padx=6, pady=(0, 4))

        bar = ttk.Frame(self)
        bar.pack(side="top", fill="x", padx=8, pady=(8, 2))
        self.save_button = ttk.Button(bar, text="Save", command=self.save)
        self.save_button.pack(side="left", padx=3)
        self.discard_button = ttk.Button(bar, text="Discard changes", command=self.discard)
        self.discard_button.pack(side="left", padx=3)
        self.remove_button = ttk.Button(bar, text="Remove saved token", command=self.remove_token)
        self.remove_button.pack(side="left", padx=3)
        self.state_label = ttk.Label(bar, textvariable=self.state_text)
        self.state_label.pack(side="left", padx=10)
        self.test_button = ttk.Button(bar, text="Test connection", command=self.test)
        self.test_button.pack(side="right", padx=3)

        box = ttk.LabelFrame(self, text="Test connection (read-only; uses the boxes as they are, saved or not)")
        box.pack(fill="both", expand=True, padx=8, pady=(4, 8))
        self.results = tk.Text(box, height=7, wrap="word", state="disabled", font=("Segoe UI", 9))
        self.results.pack(fill="both", expand=True, padx=4, pady=4)

    def _browse_cookie(self):
        current = self.vars["cookie_file"].get()
        path = filedialog.askopenfilename(title="The file holding the ALM Cookie header",
                                          initialdir=os.path.dirname(current) if current else ROOT,
                                          filetypes=(("Text files", "*.txt"), ("All files", "*.*")))
        if path:
            self.vars["cookie_file"].set(os.path.normpath(path))

    # ----- test connection --------------------------------------------------------------------------------------------
    def test(self, ado_factory=None, alm_factory=None):
        settings, token = self.boxes(), self.token.get().strip() or self.active_token()
        self.test_button.state(["disabled"])
        self._show([(None, "Checking...")])

        def work():
            try:
                lines = connection_checks.check_ado(settings, token, ado_factory)
                lines += connection_checks.check_alm(settings, alm_factory)
            except Exception as e:                      # never leave the button disabled
                lines = [(False, f"The check itself failed: {e}")]
            self.checks.put(lines)
        threading.Thread(target=work, daemon=True).start()

    def _poll(self):
        try:
            while True:
                self._show(self.checks.get_nowait())
                self.test_button.state(["!disabled"])
        except queue.Empty:
            pass
        self._poll_job = self.after(150, self._poll)

    def _show(self, lines):
        self.results.config(state="normal")
        self.results.delete("1.0", "end")
        self.results.insert("1.0", "\n".join(MARKS[ok] + text for ok, text in lines))
        self.results.config(state="disabled")

    def destroy(self):
        if getattr(self, "_poll_job", None) is not None:
            self.after_cancel(self._poll_job)
            self._poll_job = None
        super().destroy()
