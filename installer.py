"""Portfolio installer and project launcher."""

import argparse
import errno
from pathlib import Path
import queue
import sys
import threading

import catalog
import host
from packages import InstallError, ModifiedError, Store, select_target

VERSION = "0.2.0"


def explain(exc):
    """Turn an operating-system error into something a person can act on."""
    if isinstance(exc, (InstallError, host.HostError)):
        return str(exc)
    if isinstance(exc, OSError) and exc.errno in (errno.ENOSPC, errno.EDQUOT if hasattr(errno, "EDQUOT") else -1):
        return "The disk is full. Free some space and try again."
    if isinstance(exc, PermissionError):
        return f"This account cannot write to the install folder: {exc.filename or 'unknown location'}"
    return f"Setup could not finish: {exc}"


class Window:
    """The desktop window. Slow work runs on a thread, and results come back through a queue."""

    def __init__(self, store, system, architecture, project=None):
        import tkinter as tk
        from tkinter import messagebox, ttk

        self.store, self.system, self.architecture = store, system, architecture
        self.results, self.busy = queue.Queue(), False
        self.open_page, self.open_program = host.open_page, host.open_program
        self.confirm = messagebox.askyesno
        try:
            self.root = root = tk.Tk()
        except tk.TclError as exc:
            raise InstallError(f"A working desktop display is required ({exc}).") from exc
        root.title("Portfolio Install")
        root.minsize(720, 560)
        root.columnconfigure(0, weight=1)
        root.rowconfigure(0, weight=1)
        panel = ttk.Frame(root, padding=22)
        panel.grid(sticky="nsew")
        panel.columnconfigure(0, weight=1)
        panel.rowconfigure(2, weight=1)
        ttk.Label(panel, text="Install or open a project",
                  font=("TkDefaultFont", 19, "bold")).grid(sticky="w")
        ttk.Label(panel, text=host.describe(system, architecture)).grid(sticky="w", pady=(4, 14))

        self.choices = ttk.Treeview(panel, columns=("how",), selectmode="browse", height=12)
        self.choices.heading("#0", text="Project", anchor="w")
        self.choices.heading("how", text="How you get it", anchor="w")
        self.choices.column("#0", width=390)
        self.choices.column("how", width=230)
        self.choices.grid(row=2, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(panel, orient="vertical", command=self.choices.yview)
        scroll.grid(row=2, column=1, sticky="ns")
        self.choices.configure(yscrollcommand=scroll.set)
        for item in catalog.PROJECTS:
            self.choices.insert("", "end", iid=item.repo, text=item.name)

        self.details = ttk.Label(panel, wraplength=660, justify="left")
        self.details.grid(row=3, column=0, sticky="w", pady=(12, 8))
        controls = ttk.Frame(panel)
        controls.grid(row=4, column=0, sticky="w")
        self.primary = ttk.Button(controls, default="active")
        self.secondary = ttk.Button(controls)
        self.back = ttk.Button(controls, text="Go back a version", command=lambda: self.work("rollback"))
        self.github = ttk.Button(controls, text="Project on GitHub",
                                 command=lambda: self.browse(self.selected().github))
        self.bar = ttk.Progressbar(panel, maximum=100)
        self.message = ttk.Label(panel, wraplength=660, justify="left")
        self.message.grid(row=6, column=0, sticky="w", pady=(8, 0))
        panel.bind("<Configure>", lambda event: [label.configure(wraplength=max(300, event.width - 50))
                                                  for label in (self.details, self.message)])
        self.choices.bind("<<TreeviewSelect>>", lambda _event: self.show())
        self.choices.bind("<Return>", lambda _event: self.primary.invoke())
        for item in catalog.PROJECTS:
            self.label(item)
        self.select((project or catalog.PROJECTS[0]).repo)

    def selected(self):
        chosen = self.choices.selection()
        return catalog.find(chosen[0]) if chosen else catalog.PROJECTS[0]

    def select(self, repo):
        self.choices.selection_set(repo)
        self.choices.focus(repo)
        self.choices.see(repo)
        self.choices.focus_set()
        self.show()

    def available(self, project):
        """Return why this computer cannot install the project, or an empty string if it can."""
        if not project.package:
            return "none"
        try:
            select_target(project.package, self.system, self.architecture)
        except InstallError as exc:
            return str(exc)
        return ""

    def label(self, project):
        how = project.outcome
        if project.package:
            state = self.store.status(project.package)
            if state.installed:
                how = "Installed" if state.revision >= project.package.revision else "Installed, update ready"
            elif how == catalog.INSTALL and self.available(project):
                how = catalog.GUIDE
        self.choices.set(project.repo, "how", how)

    def show(self, keep_message=False):
        """Describe the selected project and offer the one action that fits it."""
        project = self.selected()
        blocked = self.available(project)
        state = self.store.status(project.package) if project.package else None
        self.label(project)
        text = project.summary
        if project.package and blocked:
            text += f"\n{blocked}"
        self.details.configure(text=text)
        actions = []
        if project.website:
            actions.append(("Open website", lambda: self.browse(project.website)))
        if project.package and state.installed:
            copy = "offline copy" if project.website else "installed app"
            actions.append((f"Open {copy}", lambda: self.work("open")))
            if state.revision < project.package.revision and not blocked:
                actions.append((f"Update {copy}", lambda: self.work("install")))
        elif project.package and not blocked:
            title = "Install offline copy" if project.website else "Install and open"
            actions.append((title, lambda: self.work("install")))
        if not actions:
            actions.append(("Open setup guide", lambda: self.browse(project.setup)))
        for button in (self.primary, self.secondary, self.back, self.github):
            button.pack_forget()
        # An installed app with an update shows Open first, so nothing changes without a clear choice.
        for button, (title, command) in zip((self.primary, self.secondary), actions):
            button.configure(text=title, command=command)
            button.pack(side="left", padx=(0, 8))
        for title, command in actions[2:]:
            self.back.configure(text=title, command=command)
            self.back.pack(side="left", padx=(0, 8))
        if state and state.previous and len(actions) < 3:
            self.back.configure(text="Go back a version", command=lambda: self.work("rollback"))
            self.back.pack(side="left", padx=(0, 8))
        self.github.pack(side="left")
        for button in (self.primary, self.secondary, self.back):
            button.state(["disabled" if self.busy else "!disabled"])
        if not keep_message and not self.busy:
            self.message.configure(text="")

    def browse(self, address):
        if self.open_page(address, self.system):
            self.message.configure(text="Opened in your browser.")
        else:
            self.message.configure(text=f"Open this address in your browser: {address}")

    def work(self, action, **options):
        """Run one store action on a thread. `action` is install, open or rollback."""
        if self.busy:
            return
        project, self.busy = self.selected(), True
        self.message.configure(text={"install": "Downloading and checking files…", "open": "Checking files…",
                                     "rollback": "Going back a version…"}[action])
        self.bar.configure(value=0)
        if action == "install":
            self.bar.grid(row=5, column=0, sticky="ew", pady=(10, 0))
        self.show(keep_message=True)

        # The thread must not hold the window: Tk may only be released on the main thread.
        store, results = self.store, self.results

        def run():
            try:
                if action == "install":
                    done = store.install(project.package, lambda count, total:
                                         results.put(("progress", project, count / total)), **options)
                else:
                    done = getattr(store, action)(project.package)
            except Exception as exc:  # Every failure must reach the window; a dead thread would leave it waiting.
                results.put(("failed", project, exc))
            else:
                results.put(("done", project, done))

        threading.Thread(target=run, daemon=True).start()
        self.root.after(50, self.collect)

    def collect(self):
        while True:
            try:
                kind, project, value = self.results.get_nowait()
            except queue.Empty:
                self.root.after(50, self.collect)
                return
            if kind == "progress":
                self.bar.configure(value=100 * value)
                continue
            break
        self.busy = False
        self.bar.grid_remove()
        self.show(keep_message=True)
        self.label(project)
        if kind == "done":
            self.launch(project, value)
        else:
            self.failed(project, value)

    def launch(self, project, installed):
        page = installed.kind == "page"
        opened = (self.open_page(installed.entry, self.system) if page
                  else self.open_program(installed.entry, self.system, installed.kind == "terminal"))
        lines = [f"{project.name} {installed.version} is ready."] if opened else [
            f"{project.name} is installed. Open it yourself from: {installed.entry}"]
        self.message.configure(text="\n".join(lines + ([installed.note] if installed.note else [])))

    def failed(self, project, exc):
        self.message.configure(text=explain(exc))
        self.select(project.repo) if self.selected() != project else None
        self.message.configure(text=explain(exc))
        if isinstance(exc, ModifiedError) and not self.available(project) and self.confirm(
                "Changed files found",
                f"{explain(exc)}\n\nKeep your changed copy in a separate folder and install a clean one?",
                parent=self.root):
            self.work("install", set_aside=True)


def show_window(system, architecture, root=None, project=None):
    window = Window(Store(root or host.data_home(system), system, architecture), system, architecture, project)
    window.root.mainloop()


def list_projects(system, architecture):
    lines = [f"{system} / {architecture}"]
    for project in catalog.PROJECTS:
        route = project.outcome
        if project.package:
            try:
                select_target(project.package, system, architecture)
            except InstallError:
                route = catalog.GUIDE
        lines.append(f"{project.name}: {route}. {project.website or project.setup}")
    return "\n".join(lines)


def report_failure(message):
    """Windowed builds have no console, so show the problem on screen when that is possible."""
    if sys.stderr is not None:
        print(message, file=sys.stderr)
    if getattr(sys, "frozen", False):
        try:
            from tkinter import messagebox
            messagebox.showerror("Portfolio Install", message)
        except Exception:
            pass
    raise SystemExit(1)


def main(arguments=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version=VERSION)
    parser.add_argument("--list", action="store_true", help="show this computer and every project's route")
    parser.add_argument("--project", help="open the window with this project selected")
    parser.add_argument("--self-test", metavar="REPORT", type=Path,
                        help="drive the window against live GitHub in a temporary folder and write a JSON report")
    parser.add_argument("--open-for-real", action="store_true",
                        help="with --self-test, also open the pages in this computer's browser")
    options = parser.parse_args(arguments)
    system, architecture = host.detect_platform()
    if options.list:
        if sys.stdout is not None:
            print(list_projects(system, architecture))
        return
    if options.self_test:
        import selftest
        raise SystemExit(selftest.run(options.self_test, system, architecture, options.open_for_real))
    try:
        project = catalog.find(options.project) if options.project else None
    except KeyError:
        parser.error(f"unknown project: {options.project}")
    try:
        show_window(system, architecture, project=project)
    except (ImportError, InstallError, host.HostError) as exc:
        report_failure(f"Portfolio Install could not open. {exc}")


if __name__ == "__main__":
    main()
