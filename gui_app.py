"""Interface graphique Tkinter pour configurer et lancer le scénario."""

from __future__ import annotations

import os
import queue
import re
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from tkinter import filedialog, messagebox, scrolledtext, ttk
import tkinter as tk

from dotenv import dotenv_values, set_key


PROJECT_ROOT = Path(__file__).resolve().parent
ENV_FILE = PROJECT_ROOT / ".env"


@dataclass(frozen=True)
class FieldSpec:
    key: str
    label: str
    help_text: str
    default: str = ""
    secret: bool = False
    browse: str = ""


FORM_PAGES = (
    {
        "title": "1. Source — Google Sheets",
        "description": (
            "Choisissez le tableur et l’onglet contenant les sujets. "
            "Le scénario lit A:H, puis met à jour le statut en F."
        ),
        "fields": (
            FieldSpec(
                "GOOGLE_SHEETS_ID",
                "ID du tableur Google",
                "Identifiant du tableur dans son URL.",
            ),
            FieldSpec(
                "GOOGLE_SHEET_NAME",
                "Nom de l’onglet",
                "Nom de l’onglet source, généralement « Articles ».",
                "Articles",
            ),
            FieldSpec(
                "GOOGLE_SERVICE_ACCOUNT_FILE",
                "Fichier JSON du compte de service (facultatif)",
                "Utile pour Sheets et Drive. Blogger exige aussi une autorisation OAuth utilisateur.",
                browse="json",
            ),
        ),
        "required": ("GOOGLE_SHEETS_ID", "GOOGLE_SHEET_NAME"),
    },
    {
        "title": "2. Rédaction — Gemini",
        "description": (
            "Gemini rédige un article de voyage en anglais à partir du sujet sélectionné. "
            "La clé est masquée à l’écran."
        ),
        "fields": (
            FieldSpec(
                "GEMINI_API_KEY",
                "Clé API Gemini",
                "Clé créée dans Google AI Studio.",
                secret=True,
            ),
        ),
        "required": ("GEMINI_API_KEY",),
    },
    {
        "title": "3. Illustration — Unsplash",
        "description": (
            "Une photo paysage correspondant à la destination est recherchée et son crédit "
            "est ajouté au document."
        ),
        "fields": (
            FieldSpec(
                "UNSPLASH_ACCESS_KEY",
                "Clé d’accès Unsplash",
                "Access Key d’une application Unsplash enregistrée.",
                secret=True,
            ),
        ),
        "required": ("UNSPLASH_ACCESS_KEY",),
    },
    {
        "title": "4. Archive — Google Drive",
        "description": (
            "Un document Google Docs est créé dans le dossier choisi. Le même jeton OAuth "
            "utilisateur est partagé par les services Google du scénario."
        ),
        "fields": (
            FieldSpec(
                "GOOGLE_DRIVE_FOLDER_ID",
                "ID du dossier Drive",
                "Les identifiants utilisés par le scénario doivent avoir accès à ce dossier.",
            ),
            FieldSpec(
                "GOOGLE_OAUTH_CLIENT_ID",
                "ID client OAuth Google",
                "Client Desktop, requis seulement si le jeton OAuth doit être créé.",
            ),
            FieldSpec(
                "GOOGLE_OAUTH_CLIENT_SECRET",
                "Secret client OAuth Google",
                "Secret associé au client Desktop; jamais celui d’un client Web Make.",
                secret=True,
            ),
            FieldSpec(
                "GOOGLE_TOKEN_FILE",
                "Fichier du jeton OAuth",
                "Chemin relatif au projet ou chemin absolu. Le jeton est créé après autorisation.",
                "token.json",
                browse="json",
            ),
        ),
        "required": (
            "GOOGLE_DRIVE_FOLDER_ID",
        ),
    },
    {
        "title": "5. Publication — Blogger",
        "description": (
            "Le statut LIVE publie immédiatement; choisissez DRAFT pour éviter une publication "
            "publique. Le blog est lu dans la configuration du profil."
        ),
        "fields": (
            FieldSpec(
                "BLOGGER_BLOG_ID",
                "ID du blog Blogger",
                "ID du blog cible dans Blogger.",
            ),
            FieldSpec(
                "BLOGGER_POST_STATUS",
                "Statut de publication",
                "LIVE publie immédiatement; DRAFT crée un brouillon.",
                "LIVE",
            ),
        ),
        "required": ("BLOGGER_BLOG_ID",),
    },
)

FIELD_SPECS = {
    field.key: field
    for page in FORM_PAGES
    for field in page["fields"]
}


def _usable(value: str | None) -> bool:
    """Retourne si une valeur est présente et ne contient pas un placeholder."""
    normalized = (value or "").strip()
    return bool(normalized) and not normalized.startswith(("VOTRE_", "A_REMPLIR"))


def parse_publish_interval(value: str) -> int:
    """Valide un nombre entier positif de minutes."""
    normalized = value.strip()
    if not re.fullmatch(r"[0-9]+", normalized):
        raise ValueError("L’intervalle doit être un nombre entier de minutes.")
    interval = int(normalized)
    if interval < 1:
        raise ValueError("L’intervalle doit être supérieur ou égal à 1 minute.")
    return interval


class ScenarioApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("Travel Blogger — Assistant de configuration")
        self.root.geometry("1040x790")
        self.root.minsize(860, 650)
        self.root.configure(bg="#f3f6fb")

        self.log_queue: queue.Queue = queue.Queue()
        self.result_queue: queue.Queue = queue.Queue()
        self.field_vars: dict[str, tk.StringVar] = {}
        self.secret_visibility: dict[str, bool] = {}
        self.page_buttons: list[ttk.Button] = []
        self.running = False
        self.process: subprocess.Popen | None = None
        self.process_kind: str | None = None
        self.closing = False
        self.stop_requested = False
        self.next_publication_at: float | None = None
        self.scheduler_error: str | None = None
        self.no_rows_result = False

        self._configure_style()
        self._load_values()
        self._build_layout()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.root.after(100, self._drain_queues)

    def _configure_style(self) -> None:
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass

        style.configure(".", font=("Segoe UI", 10))
        style.configure("TFrame", background="#f3f6fb")
        style.configure("Card.TFrame", background="#ffffff")
        style.configure("TLabel", background="#f3f6fb", foreground="#243247")
        style.configure("Card.TLabel", background="#ffffff", foreground="#243247")
        style.configure(
            "Title.TLabel",
            background="#f3f6fb",
            foreground="#14263d",
            font=("Segoe UI Semibold", 20),
        )
        style.configure(
            "Subtitle.TLabel",
            background="#f3f6fb",
            foreground="#5c6b7e",
            font=("Segoe UI", 10),
        )
        style.configure(
            "Section.TLabel",
            background="#ffffff",
            foreground="#14263d",
            font=("Segoe UI Semibold", 15),
        )
        style.configure(
            "FieldLabel.TLabel",
            background="#ffffff",
            foreground="#243247",
            font=("Segoe UI Semibold", 10),
        )
        style.configure(
            "Help.TLabel",
            background="#ffffff",
            foreground="#68778b",
            font=("Segoe UI", 9),
        )
        style.configure(
            "TNotebook",
            background="#f3f6fb",
            borderwidth=0,
            tabmargins=(0, 5, 0, 0),
        )
        style.configure(
            "TNotebook.Tab",
            padding=(13, 9),
            background="#e5ebf3",
            foreground="#415269",
            font=("Segoe UI Semibold", 9),
        )
        style.map(
            "TNotebook.Tab",
            background=[("selected", "#ffffff"), ("active", "#d9e4f2")],
            foreground=[("selected", "#155eef")],
        )
        style.configure(
            "TButton",
            padding=(12, 8),
            background="#e6edf6",
            foreground="#243247",
            borderwidth=0,
        )
        style.map(
            "TButton",
            background=[("active", "#d5e1f0"), ("disabled", "#edf0f4")],
            foreground=[("disabled", "#9aa5b3")],
        )
        style.configure(
            "Primary.TButton",
            padding=(16, 10),
            background="#155eef",
            foreground="#ffffff",
            font=("Segoe UI Semibold", 10),
        )
        style.map(
            "Primary.TButton",
            background=[("active", "#0f4bc4"), ("disabled", "#a9bde5")],
            foreground=[("disabled", "#f7f9fc")],
        )
        style.configure(
            "Status.TLabel",
            background="#f3f6fb",
            foreground="#516174",
            font=("Segoe UI Semibold", 10),
        )
        style.configure(
            "TEntry",
            padding=8,
            fieldbackground="#ffffff",
            foreground="#172b45",
        )
        style.configure(
            "Horizontal.TProgressbar",
            troughcolor="#e2e8f0",
            background="#155eef",
        )

    def _load_values(self) -> None:
        saved = dotenv_values(ENV_FILE)
        interval = os.environ.get("PUBLISH_INTERVAL_MINUTES")
        if interval is None:
            interval = saved.get("PUBLISH_INTERVAL_MINUTES")
        self.interval_var = tk.StringVar(value=str(interval or "60"))
        for key, spec in FIELD_SPECS.items():
            value = os.environ.get(key)
            if value is None:
                value = saved.get(key)
            if value is None:
                value = spec.default
            self.field_vars[key] = tk.StringVar(value=str(value))
            self.secret_visibility[key] = False

    def _build_layout(self) -> None:
        outer = ttk.Frame(self.root, padding=(28, 22, 28, 24))
        outer.pack(fill="both", expand=True)

        header = ttk.Frame(outer)
        header.pack(fill="x", pady=(0, 16))
        title_block = ttk.Frame(header)
        title_block.pack(side="left", fill="x", expand=True)
        ttk.Label(title_block, text="Travel Blogger", style="Title.TLabel").pack(anchor="w")
        ttk.Label(
            title_block,
            text="Configurez vos services, puis lancez le scénario en toute simplicité.",
            style="Subtitle.TLabel",
        ).pack(anchor="w", pady=(3, 0))
        ttk.Label(
            header,
            text="CONFIGURATION LOCALE",
            background="#e7efff",
            foreground="#155eef",
            padding=(12, 7),
            font=("Segoe UI Semibold", 8),
        ).pack(side="right", anchor="n")

        self.notebook = ttk.Notebook(outer)
        self.notebook.pack(fill="both", expand=True)
        for page_index, page in enumerate(FORM_PAGES):
            page_frame = ttk.Frame(self.notebook, style="Card.TFrame", padding=(24, 22))
            self.notebook.add(page_frame, text=page["title"])
            self._build_form_page(page_frame, page_index, page)

        dashboard = ttk.Frame(self.notebook, style="Card.TFrame", padding=(24, 22))
        self.notebook.add(dashboard, text="Exécution")
        self._build_dashboard(dashboard)

    def _build_form_page(self, parent: ttk.Frame, page_index: int, page: dict) -> None:
        ttk.Label(parent, text=page["title"], style="Section.TLabel").pack(anchor="w")
        ttk.Label(
            parent,
            text=page["description"],
            style="Help.TLabel",
            wraplength=850,
            justify="left",
        ).pack(anchor="w", pady=(7, 18))

        for spec in page["fields"]:
            self._build_field(parent, spec)

        if page_index == 3:
            ttk.Label(
                parent,
                text=(
                    "Au premier lancement réel, Google peut ouvrir le navigateur pour "
                    "autoriser l’accès. Ne partagez pas le fichier token.json."
                ),
                style="Help.TLabel",
                wraplength=850,
                justify="left",
            ).pack(anchor="w", pady=(6, 0))
        elif page_index == 4:
            ttk.Label(
                parent,
                text=(
                    "Le module de récupération d’URL (étape 6) n’est pas appelé pour un "
                    "brouillon. La mise à jour Sheets (étape 7) est exécutée automatiquement."
                ),
                style="Help.TLabel",
                wraplength=850,
                justify="left",
            ).pack(anchor="w", pady=(6, 0))

        footer = ttk.Frame(parent, style="Card.TFrame")
        footer.pack(side="bottom", fill="x", pady=(22, 0))
        ttk.Button(
            footer,
            text="Précédent",
            command=lambda i=page_index: self._navigate(i - 1),
            state="disabled" if page_index == 0 else "normal",
        ).pack(side="left")
        ttk.Button(
            footer,
            text="Vérifier les champs",
            command=lambda p=page: self._validate_page(p),
        ).pack(side="left", padx=(8, 0))
        ttk.Button(
            footer,
            text="Enregistrer la configuration",
            command=lambda p=page: self._save_page(p),
        ).pack(side="right")
        ttk.Button(
            footer,
            text="Suivant" if page_index < len(FORM_PAGES) - 1 else "Tableau de bord",
            style="Primary.TButton",
            command=lambda i=page_index: self._navigate(i + 1),
        ).pack(side="right", padx=(0, 8))

    def _build_field(self, parent: ttk.Frame, spec: FieldSpec) -> None:
        wrapper = ttk.Frame(parent, style="Card.TFrame")
        wrapper.pack(fill="x", pady=(0, 15))
        ttk.Label(wrapper, text=spec.label, style="FieldLabel.TLabel").pack(anchor="w")
        ttk.Label(
            wrapper,
            text=spec.help_text,
            style="Help.TLabel",
            wraplength=850,
            justify="left",
        ).pack(anchor="w", pady=(3, 6))

        row = ttk.Frame(wrapper, style="Card.TFrame")
        row.pack(fill="x")
        entry = ttk.Entry(
            row,
            textvariable=self.field_vars[spec.key],
            show="*" if spec.secret else "",
        )
        entry.pack(side="left", fill="x", expand=True)
        if spec.secret:
            ttk.Button(
                row,
                text="Afficher",
                command=lambda key=spec.key, widget=entry: self._toggle_secret(key, widget),
            ).pack(side="left", padx=(8, 0))
        if spec.browse:
            ttk.Button(
                row,
                text="Parcourir…",
                command=lambda key=spec.key, kind=spec.browse: self._browse_file(key, kind),
            ).pack(side="left", padx=(8, 0))

    def _build_dashboard(self, parent: ttk.Frame) -> None:
        ttk.Label(parent, text="Tableau de bord", style="Section.TLabel").pack(anchor="w")
        ttk.Label(
            parent,
            text=(
                "Lancez les étapes de bout en bout. Le mode test utilise des réponses simulées "
                "et ne contacte aucun service externe."
            ),
            style="Help.TLabel",
            wraplength=850,
            justify="left",
        ).pack(anchor="w", pady=(7, 17))

        launch_card = ttk.Frame(parent, style="Card.TFrame", padding=(16, 14))
        launch_card.pack(fill="x", pady=(0, 16))
        interval_row = ttk.Frame(launch_card, style="Card.TFrame")
        interval_row.pack(fill="x", pady=(0, 10))
        ttk.Label(
            interval_row,
            text="Intervalle de publication (minutes)",
            style="FieldLabel.TLabel",
        ).pack(side="left")
        self.interval_input = ttk.Spinbox(
            interval_row,
            from_=1,
            to=1000000,
            increment=1,
            textvariable=self.interval_var,
            width=10,
        )
        self.interval_input.pack(side="left", padx=(10, 0))
        ttk.Label(
            interval_row,
            text="La planification lance une exécution réelle immédiatement.",
            style="Help.TLabel",
        ).pack(side="left", padx=(12, 0))

        self.mock_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(
            launch_card,
            text="Mode Test / Mock pour « Publier maintenant » (aucun appel API)",
            variable=self.mock_var,
        ).pack(anchor="w")

        controls = ttk.Frame(launch_card, style="Card.TFrame")
        controls.pack(fill="x", pady=(12, 0))
        self.run_button = ttk.Button(
            controls,
            text="Publier maintenant",
            style="Primary.TButton",
            command=self._start_manual,
        )
        self.run_button.pack(side="left")
        self.automation_button = ttk.Button(
            controls,
            text="Lancer l’automatisation",
            command=self._toggle_automation,
        )
        self.automation_button.pack(side="left", padx=(8, 0))
        ttk.Button(controls, text="Effacer les logs", command=self._clear_logs).pack(
            side="left", padx=(8, 0)
        )
        self.status_var = tk.StringVar(value="Inactif — le mode Mock est activé.")
        ttk.Label(
            controls,
            textvariable=self.status_var,
            style="Status.TLabel",
        ).pack(side="right", padx=(12, 0))

        self.progress = ttk.Progressbar(
            parent,
            mode="indeterminate",
            style="Horizontal.TProgressbar",
        )
        self.progress.pack(fill="x", pady=(0, 14))

        log_header = ttk.Frame(parent, style="Card.TFrame")
        log_header.pack(fill="x", pady=(0, 7))
        ttk.Label(log_header, text="Journal d’exécution", style="FieldLabel.TLabel").pack(
            side="left"
        )
        ttk.Label(
            log_header,
            text="Les messages sont affichés au fil de l’exécution.",
            style="Help.TLabel",
        ).pack(side="right")

        self.log_text = scrolledtext.ScrolledText(
            parent,
            height=20,
            wrap="word",
            state="disabled",
            font=("Consolas", 9),
            background="#101b2a",
            foreground="#dce7f5",
            insertbackground="#ffffff",
            relief="flat",
            padx=12,
            pady=10,
        )
        self.log_text.pack(fill="both", expand=True)

        ttk.Button(
            parent,
            text="Retour à la configuration",
            command=lambda: self._navigate(0),
        ).pack(anchor="w", pady=(12, 0))

    def _toggle_secret(self, key: str, entry: ttk.Entry) -> None:
        visible = not self.secret_visibility[key]
        self.secret_visibility[key] = visible
        entry.configure(show="" if visible else "*")
        button = entry.master.winfo_children()[1]
        button.configure(text="Masquer" if visible else "Afficher")

    def _browse_file(self, key: str, kind: str) -> None:
        filetypes = [("Fichiers JSON", "*.json"), ("Tous les fichiers", "*.*")]
        selected = filedialog.askopenfilename(
            title="Choisir le fichier JSON",
            initialdir=str(PROJECT_ROOT),
            filetypes=filetypes if kind == "json" else [("Tous les fichiers", "*.*")],
        )
        if selected:
            self.field_vars[key].set(selected)

    def _navigate(self, index: int) -> None:
        self.notebook.select(max(0, min(index, len(FORM_PAGES))))

    def _missing_keys(self, keys: tuple[str, ...]) -> list[str]:
        missing = []
        for key in keys:
            if not _usable(self.field_vars[key].get()):
                missing.append(FIELD_SPECS[key].label)
        return missing

    def _validate_page(self, page: dict) -> None:
        missing = self._missing_keys(page["required"])
        if missing:
            messagebox.showwarning(
                "Configuration incomplète",
                "Renseignez les champs obligatoires suivants :\n\n• "
                + "\n• ".join(missing),
                parent=self.root,
            )
            return
        messagebox.showinfo(
            "Vérification terminée",
            "Les champs obligatoires de cette page sont renseignés.",
            parent=self.root,
        )

    def _save_page(self, page: dict) -> None:
        self._save_fields(field.key for field in page["fields"])

    def _save_fields(self, keys) -> bool:
        try:
            for key in keys:
                value = self.field_vars[key].get().strip()
                set_key(str(ENV_FILE), key, value, quote_mode="always", encoding="utf-8")
                os.environ[key] = value
        except (OSError, PermissionError, UnicodeError) as error:
            messagebox.showerror(
                "Enregistrement impossible",
                f"Le fichier .env n’a pas pu être mis à jour :\n{error}",
                parent=self.root,
            )
            return False
        return True

    def _validate_pipeline(self, mock: bool) -> bool:
        if mock:
            return True
        keys = (
            "GOOGLE_SHEETS_ID",
            "GOOGLE_SHEET_NAME",
            "GEMINI_API_KEY",
            "UNSPLASH_ACCESS_KEY",
            "GOOGLE_DRIVE_FOLDER_ID",
            "BLOGGER_BLOG_ID",
        )
        missing = self._missing_keys(keys)
        token_value = self.field_vars["GOOGLE_TOKEN_FILE"].get().strip()
        token_path = Path(token_value)
        if not token_path.is_absolute():
            token_path = PROJECT_ROOT / token_path
        if not token_path.is_file():
            missing.extend(
                self._missing_keys(
                    ("GOOGLE_OAUTH_CLIENT_ID", "GOOGLE_OAUTH_CLIENT_SECRET")
                )
            )
        service_account = self.field_vars["GOOGLE_SERVICE_ACCOUNT_FILE"].get().strip()
        if _usable(service_account):
            credentials_path = Path(service_account)
            if not credentials_path.is_absolute():
                credentials_path = PROJECT_ROOT / credentials_path
            if not credentials_path.is_file():
                missing.append("Fichier JSON du compte de service (introuvable)")
        if missing:
            messagebox.showwarning(
                "Configuration incomplète",
                "Complétez la configuration avant le lancement réel :\n\n• "
                + "\n• ".join(missing),
                parent=self.root,
            )
            return False
        return True

    def _save_interval(self, interval: int) -> bool:
        value = str(interval)
        try:
            set_key(
                str(ENV_FILE),
                "PUBLISH_INTERVAL_MINUTES",
                value,
                quote_mode="never",
                encoding="utf-8",
            )
        except (OSError, PermissionError, UnicodeError) as error:
            messagebox.showerror(
                "Enregistrement impossible",
                f"L’intervalle n’a pas pu être enregistré dans .env :\n{error}",
                parent=self.root,
            )
            return False
        os.environ["PUBLISH_INTERVAL_MINUTES"] = value
        self.interval_var.set(value)
        return True

    def _start_manual(self) -> None:
        if self.running:
            return
        mock = self.mock_var.get()
        if not self._validate_pipeline(mock):
            return
        if not self._save_fields(FIELD_SPECS.keys()):
            return

        command = [sys.executable, "main.py", "--json"]
        if mock:
            command.append("--mock")
        self._launch_process("manual", command)

    def _toggle_automation(self) -> None:
        if self.process_kind == "automation":
            self._request_stop()
            return
        if self.running:
            return

        try:
            interval = parse_publish_interval(self.interval_var.get())
        except ValueError as error:
            messagebox.showwarning(
                "Intervalle invalide",
                f"{error}\nSaisissez un nombre entier supérieur ou égal à 1.",
                parent=self.root,
            )
            self.status_var.set("Erreur — intervalle invalide.")
            return
        if not self._validate_pipeline(mock=False):
            return
        if not self._save_fields(FIELD_SPECS.keys()) or not self._save_interval(interval):
            return
        self._launch_process(
            "automation",
            [sys.executable, str(PROJECT_ROOT / "scheduler.py"), "--control-stdin"],
        )

    def _launch_process(self, kind: str, command: list[str]) -> None:
        try:
            process_environment = os.environ.copy()
            process_environment.pop("BLOG_PROFILE", None)
            self.process = subprocess.Popen(
                command,
                cwd=str(PROJECT_ROOT),
                env=process_environment,
                stdin=subprocess.PIPE if kind == "automation" else subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
            )
        except OSError as error:
            self.process = None
            self.process_kind = None
            self.running = False
            self.status_var.set("Erreur — impossible de démarrer.")
            self._append_log(f"Erreur de démarrage : {error}")
            self._update_controls()
            messagebox.showerror(
                "Démarrage impossible",
                f"Le processus n’a pas pu être démarré :\n{error}",
                parent=self.root,
            )
            return

        self.process_kind = kind
        self.running = True
        self.stop_requested = False
        self.no_rows_result = False
        self.next_publication_at = None
        self.scheduler_error = None
        self.notebook.select(len(FORM_PAGES))
        self.progress.start(12)
        self._append_log(
            "Démarrage du planificateur." if kind == "automation"
            else "Démarrage de la publication immédiate."
        )
        self.status_var.set(
            "Automatisation en cours…" if kind == "automation" else "Publication en cours…"
        )
        self._update_controls()
        threading.Thread(
            target=self._watch_process,
            args=(self.process, kind),
            name=f"travel-blogger-{kind}",
            daemon=True,
        ).start()

    def _watch_process(self, process: subprocess.Popen, kind: str) -> None:
        try:
            if process.stdout is not None:
                for line in process.stdout:
                    self.log_queue.put(f"[{kind.upper()}] {line.rstrip()}")
        except OSError as error:
            self.log_queue.put(f"[{kind.upper()}] Erreur de lecture des logs : {error}")
        finally:
            if process.stdout is not None:
                process.stdout.close()
            self.result_queue.put((kind, process.wait()))

    def _request_stop(self) -> None:
        process = self.process
        if process is None or self.stop_requested:
            return
        if self.process_kind == "automation":
            self.stop_requested = True
            try:
                if process.stdin is not None:
                    process.stdin.write("STOP\n")
                    process.stdin.flush()
                    process.stdin.close()
                self.status_var.set("Arrêt de l’automatisation en cours…")
                self._append_log("Commande d’arrêt envoyée au planificateur.")
            except (OSError, ValueError) as error:
                self._append_log(f"Impossible d’envoyer la commande d’arrêt : {error}")
                self.status_var.set("Erreur lors de l’arrêt — consultez les logs.")
        else:
            self._terminate_process(process)

    @staticmethod
    def _terminate_process(process: subprocess.Popen) -> None:
        try:
            process.terminate()
        except OSError:
            return

        def wait_then_kill() -> None:
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()

        threading.Thread(target=wait_then_kill, name="travel-blogger-stop", daemon=True).start()

    def _handle_process_log(self, message: str) -> None:
        if self.process_kind == "manual" and '"status": "no_rows"' in message:
            self.no_rows_result = True
        if self.process_kind == "automation":
            if "Démarrage de main.py --json" in message:
                self.next_publication_at = None
                self.scheduler_error = None
                self.status_var.set("En cours — publication automatique.")
            elif "Planificateur démarré" in message:
                self.status_var.set("En cours — première publication.")

            return_code = re.search(r"Code de retour de main\.py\s*:\s*(-?\d+)", message)
            if return_code:
                code = int(return_code.group(1))
                self.scheduler_error = None if code == 0 else f"Erreur (code {code})"

            next_run = re.search(
                r"Prochaine exécution dans ([0-9]+(?:\.[0-9]+)?) seconde",
                message,
            )
            if next_run:
                self.next_publication_at = time.monotonic() + float(next_run.group(1))

    def _drain_queues(self) -> None:
        while True:
            try:
                message = self.log_queue.get_nowait()
            except queue.Empty:
                break
            self._handle_process_log(message)
            self._append_log(message)

        try:
            kind, return_code = self.result_queue.get_nowait()
        except queue.Empty:
            pass
        else:
            self.process = None
            self.process_kind = None
            self.running = False
            self.next_publication_at = None
            self.progress.stop()
            self._update_controls()
            if self.closing:
                self.root.destroy()
                return
            if kind == "automation":
                self.status_var.set(
                    "Inactif" if return_code == 0 else f"Erreur — planificateur ({return_code})."
                )
            else:
                if return_code == 0 and self.no_rows_result:
                    self.status_var.set("Terminé — aucune ligne admissible.")
                else:
                    self.status_var.set(
                        "Terminé" if return_code == 0
                        else f"Erreur — code de retour {return_code}."
                    )

        if self.running and self.process_kind == "automation" and self.next_publication_at:
            remaining = max(0, int(self.next_publication_at - time.monotonic() + 0.999))
            minutes, seconds = divmod(remaining, 60)
            countdown = f"{minutes} min {seconds:02d} s"
            if self.scheduler_error:
                self.status_var.set(
                    f"{self.scheduler_error} — prochaine tentative dans {countdown}."
                )
            else:
                self.status_var.set(f"Prochaine publication dans {countdown}.")
        if self.closing:
            self.root.after(100, self._drain_queues)
            return
        self.root.after(100, self._drain_queues)

    def _update_controls(self) -> None:
        self.interval_input.configure(state="disabled" if self.running else "normal")
        if self.closing:
            self.run_button.configure(state="disabled")
            self.automation_button.configure(state="disabled")
        elif self.process_kind == "automation":
            self.run_button.configure(state="disabled")
            self.automation_button.configure(
                text="Arrêter l’automatisation",
                state="normal",
            )
        elif self.running:
            self.run_button.configure(state="disabled")
            self.automation_button.configure(
                text="Lancer l’automatisation",
                state="disabled",
            )
        else:
            self.run_button.configure(state="normal")
            self.automation_button.configure(
                text="Lancer l’automatisation",
                state="normal",
            )

    def _on_close(self) -> None:
        if self.process is None:
            self.root.destroy()
            return
        self.closing = True
        self._update_controls()
        if self.process_kind == "automation":
            self._request_stop()
        else:
            self._terminate_process(self.process)

    def _append_log(self, message: str) -> None:
        self.log_text.configure(state="normal")
        self.log_text.insert("end", f"{message}\n")
        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    def _clear_logs(self) -> None:
        self.log_text.configure(state="normal")
        self.log_text.delete("1.0", "end")
        self.log_text.configure(state="disabled")


def main() -> None:
    root = tk.Tk()
    ScenarioApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
