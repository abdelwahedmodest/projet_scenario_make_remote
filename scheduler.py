"""Planificateur périodique du pipeline Travel."""
import argparse
import logging
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import threading
import time
from datetime import datetime


PROJECT_DIR = Path(__file__).resolve().parent
DEFAULT_INTERVAL_MINUTES = 60
LOGGER = logging.getLogger("travel_blogger.scheduler")
PROFILE_NAME_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*\Z")

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")


def load_environment(profile=None):
    """Charge le profil sélectionné, ou .env, sans écraser l'environnement."""
    selected_profile = profile if profile is not None else os.getenv("BLOG_PROFILE")
    if selected_profile:
        if not PROFILE_NAME_PATTERN.fullmatch(selected_profile):
            raise ValueError("Nom de profil BLOG_PROFILE invalide.")
        env_file = PROJECT_DIR / f".env.{selected_profile}"
        if not env_file.is_file():
            raise FileNotFoundError(
                f"Profil Blogger « {selected_profile} » introuvable : "
                f"le fichier {env_file.name} n'existe pas."
            )
    else:
        env_file = PROJECT_DIR / ".env"

    try:
        from dotenv import load_dotenv
    except ImportError:
        LOGGER.warning(
            "python-dotenv indisponible; seules les variables déjà définies "
            "dans l'environnement seront utilisées."
        )
        return

    load_dotenv(env_file, override=False)


def get_publish_interval(environ=None):
    """Retourne l'intervalle de publication en minutes, ou le défaut sûr."""
    values = os.environ if environ is None else environ
    raw_interval = values.get("PUBLISH_INTERVAL_MINUTES", str(DEFAULT_INTERVAL_MINUTES))
    try:
        interval = int(raw_interval)
        if interval < 1:
            raise ValueError
    except (TypeError, ValueError):
        LOGGER.warning(
            "PUBLISH_INTERVAL_MINUTES=%r invalide; utilisation de %s minutes.",
            raw_interval,
            DEFAULT_INTERVAL_MINUTES,
        )
        return DEFAULT_INTERVAL_MINUTES
    return interval


def _log_process_output(stream, stream_name):
    """Transmet chaque ligne du processus enfant dès qu'elle est disponible."""
    try:
        for line in iter(stream.readline, ""):
            LOGGER.info("main.py %s: %s", stream_name, line.rstrip())
    finally:
        stream.close()


def run_main(stop_event, profile=None):
    """Exécute le pipeline une fois et journalise son résultat."""
    started_at = datetime.now().astimezone().isoformat(timespec="seconds")
    LOGGER.info("Démarrage de main.py --json à %s.", started_at)
    process = None
    try:
        command = [sys.executable, "main.py", "--json"]
        if profile:
            command.extend(["--profile", profile])
        process = subprocess.Popen(
            command,
            cwd=str(PROJECT_DIR),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        output_threads = [
            threading.Thread(
                target=_log_process_output,
                args=(process.stdout, "stdout"),
                daemon=True,
            ),
            threading.Thread(
                target=_log_process_output,
                args=(process.stderr, "stderr"),
                daemon=True,
            ),
        ]
        for thread in output_threads:
            thread.start()
        while True:
            try:
                process.wait(timeout=0.25)
                break
            except subprocess.TimeoutExpired:
                if stop_event.is_set():
                    LOGGER.info("Arrêt demandé; envoi de terminate() à main.py.")
                    process.terminate()
                    try:
                        process.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        LOGGER.warning("main.py ne s'arrête pas; envoi de kill().")
                        process.kill()
                        process.wait()
                    break

        for thread in output_threads:
            thread.join()
        LOGGER.info("Code de retour de main.py : %s.", process.returncode)
    except Exception:
        if process is not None and process.poll() is None:
            try:
                process.terminate()
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
        LOGGER.exception("Erreur pendant l'exécution de main.py; le planificateur continue.")


def _watch_stdin_for_shutdown(stop_event):
    """Permet à une interface graphique de demander l'arrêt par stdin."""
    try:
        for line in sys.stdin:
            if line.strip().upper() == "STOP":
                LOGGER.info("Commande STOP reçue sur stdin; arrêt demandé.")
                stop_event.set()
                return
    except OSError:
        LOGGER.exception("Erreur lors de la lecture de la commande d'arrêt stdin.")


def main(control_stdin=False, profile=None):
    """Lance le pipeline immédiatement, puis selon l'intervalle configuré."""
    profile = profile or os.getenv("BLOG_PROFILE")
    if profile:
        os.environ["BLOG_PROFILE"] = profile
    load_environment(profile)
    interval_seconds = get_publish_interval() * 60
    stop_event = threading.Event()

    if control_stdin:
        threading.Thread(
            target=_watch_stdin_for_shutdown,
            args=(stop_event,),
            name="scheduler-stdin-control",
            daemon=True,
        ).start()

    def request_shutdown(signum, _frame):
        LOGGER.info("Signal %s reçu; arrêt demandé.", signum)
        stop_event.set()

    previous_handlers = {}
    for signum in (signal.SIGINT, signal.SIGTERM):
        previous_handlers[signum] = signal.signal(signum, request_shutdown)

    LOGGER.info(
        "Planificateur démarré; intervalle de %s minute(s).",
        interval_seconds // 60,
    )
    try:
        while not stop_event.is_set():
            next_run = time.monotonic() + interval_seconds
            run_main(stop_event, profile=profile)
            if stop_event.is_set():
                break

            skipped = 0
            while next_run <= time.monotonic():
                next_run += interval_seconds
                skipped += 1
            if skipped:
                LOGGER.warning(
                    "%s intervalle(s) dépassé(s) pendant l'exécution; "
                    "aucune exécution parallèle ne sera lancée.",
                    skipped,
                )
            wait_seconds = max(0, next_run - time.monotonic())
            LOGGER.info("Prochaine exécution dans %.1f seconde(s).", wait_seconds)
            stop_event.wait(wait_seconds)
    finally:
        for signum, handler in previous_handlers.items():
            signal.signal(signum, handler)
        LOGGER.info("Planificateur arrêté.")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Planificateur du pipeline Travel.")
    parser.add_argument(
        "--control-stdin",
        action="store_true",
        help="Accepter la ligne STOP sur stdin pour arrêter proprement le planificateur.",
    )
    parser.add_argument("--profile", help="Charger la configuration depuis .env.<profil>.")
    arguments = parser.parse_args()
    sys.exit(main(control_stdin=arguments.control_stdin, profile=arguments.profile))
