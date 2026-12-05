"""Interface graphique Tkinter pour configurer et lancer le scénario."""

from __future__ import annotations

import logging
import os
import queue
import threading
from contextlib import redirect_stderr, redirect_stdout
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
                "1b6nBNpwBkSod-cgCm4ibDtKx6n33V80oqw9xP5DJsNM",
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
            "Un document Google Docs est créé dans le dossier choisi. Ces identifiants OAuth "
            "sont partagés par les services Google du scénario."
        ),
        "fields": (
            FieldSpec(
                "GOOGLE_DRIVE_FOLDER_ID",
                "ID du dossier Drive",
                "Les identifiants utilisés par le scénario doivent avoir accès à ce dossier.",
                "10h6wxp52QjoMFJe0tGfc1h5l9G_R2iOz",
            ),
            FieldSpec(
                "GOOGLE_OAUTH_CLIENT_ID",
                "ID client OAuth Google",
                "Identifiant OAuth de type « Application de bureau ».",
            ),
            FieldSpec(
                "GOOGLE_OAUTH_CLIENT_SECRET",
                "Secret client OAuth Google",
                "Secret associé à l’identifiant OAuth ci-dessus.",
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
            "GOOGLE_OAUTH_CLIENT_ID",
            "GOOGLE_OAUTH_CLIENT_SECRET",
        ),
    },
    {
        "title": "5. Publication — Blogger",
        "description": (
            "Le billet est créé en brouillon sur le blog sélectionné. La ligne Sheets reçoit "
            "le statut « Brouillon »; aucune URL publique n’est écrite."
        ),
        "fields": (
            FieldSpec(
                "BLOGGER_BLOG_ID",
                "ID du blog Blogger",
                "ID du blog cible dans Blogger.",
                "7160275187958094436",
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


class QueueWriter:
    """Redirige une sortie texte vers la file de messages de l’interface."""

    def __init__(self, target: queue.Queue, prefix: str = "") -> None:
        self.target = target
        self.prefix = prefix

    def write(self, text: str) -> int:
        for line in text.splitlines():
            if line.strip():
                self.target.put(f"{self.prefix}{line}")
        return len(text)

    def flush(self) -> None:
        return None


class QueueLogHandler(logging.Handler):
    """Envoie les enregistrements Python vers la file consommée par Tkinter."""

    def __init__(self, target: queue.Queue) -> None:
        super().__init__()
        self.target = target
        self.setFormatter(logging.Formatter("%(asctime)s %(levelname)s  %(message)s"))

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self.target.put(self.format(record))
        except Exception:
            self.handleError(record)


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

        self._configure_style()
        self._load_values()
        self._build_layout()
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
        self.mock_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(
            launch_card,
            text="Mode Test / Mock (aucun appel API, aucune ressource distante créée)",
            variable=self.mock_var,
        ).pack(anchor="w")

        controls = ttk.Frame(launch_card, style="Card.TFrame")
        controls.pack(fill="x", pady=(12, 0))
        self.run_button = ttk.Button(
            controls,
            text="Lancer le scénario",
            style="Primary.TButton",
            command=self._start_pipeline,
        )
        self.run_button.pack(side="left")
        ttk.Button(controls, text="Effacer les logs", command=self._clear_logs).pack(
            side="left", padx=(8, 0)
        )
        self.status_var = tk.StringVar(value="Prêt — le mode Mock est activé.")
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
            "GOOGLE_OAUTH_CLIENT_ID",
            "GOOGLE_OAUTH_CLIENT_SECRET",
            "BLOGGER_BLOG_ID",
        )
        missing = self._missing_keys(keys)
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

    def _start_pipeline(self) -> None:
        if self.running:
            return
        mock = self.mock_var.get()
        if not self._validate_pipeline(mock):
            return
        if not self._save_fields(FIELD_SPECS.keys()):
            return

        self.running = True
        self.run_button.configure(state="disabled")
        self.status_var.set("En cours…")
        self.progress.start(12)
        self.notebook.select(len(FORM_PAGES))
        self._append_log(
            "Démarrage en mode Mock." if mock else "Démarrage du scénario réel."
        )
        worker = threading.Thread(
            target=self._run_pipeline,
            args=(mock,),
            name="travel-blogger-pipeline",
            daemon=True,
        )
        worker.start()

    def _run_pipeline(self, mock: bool) -> None:
        root_logger = logging.getLogger()
        previous_level = root_logger.level
        handler = QueueLogHandler(self.log_queue)
        root_logger.addHandler(handler)
        root_logger.setLevel(logging.INFO)
        result = None
        error = None
        try:
            with redirect_stdout(QueueWriter(self.log_queue, "SORTIE  ")), redirect_stderr(
                QueueWriter(self.log_queue, "ERREUR  ")
            ):
                import main

                result = main.run_pipeline(mock=mock)
        except Exception as caught:
            error = caught
            root_logger.exception("Échec du scénario.")
        finally:
            root_logger.removeHandler(handler)
            root_logger.setLevel(previous_level)
            self.result_queue.put((error, result))

    def _drain_queues(self) -> None:
        while True:
            try:
                message = self.log_queue.get_nowait()
            except queue.Empty:
                break
            self._append_log(message)

        try:
            error, result = self.result_queue.get_nowait()
        except queue.Empty:
            pass
        else:
            self.running = False
            self.progress.stop()
            self.run_button.configure(state="normal")
            if error is not None:
                self.status_var.set("Erreur")
                messagebox.showerror(
                    "Échec du scénario",
                    f"Le pipeline a rencontré une erreur :\n{error}",
                    parent=self.root,
                )
            elif result and result.get("status") == "no_rows":
                self.status_var.set("Terminé — aucune ligne admissible.")
            else:
                self.status_var.set("Succès")
                messagebox.showinfo(
                    "Scénario terminé",
                    "Le scénario s’est terminé avec succès.",
                    parent=self.root,
                )
        self.root.after(100, self._drain_queues)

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
