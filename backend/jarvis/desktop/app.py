"""Native JARVIS desktop window backed by an in-process loopback server."""

from __future__ import annotations

import logging
import os
import secrets
import sys
import threading
from typing import Any

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ..config import ConfigError, writable_state_dir
from .api_client import ApiClient
from .memory import MemoryStore
from .pages import ChatPage, HomePage, MemoryPage, SettingsPage
from .skills import SkillManager
from .theme import APP_QSS

log = logging.getLogger("jarvis.desktop")


class LocalBackend:
    """Run the existing FastAPI app on loopback in a background thread."""

    def __init__(self, requested_port: int = 8000) -> None:
        from ..__main__ import _select_port, _wait_for_server

        if (
            os.environ.get("JARVIS_DEV", "").strip() != "1"
            and not (os.environ.get("JARVIS_CLIENT_TOKEN") or "").strip()
        ):
            os.environ["JARVIS_CLIENT_TOKEN"] = secrets.token_urlsafe(32)
        # Load settings after ensuring a token exists so the desktop app works out of the box.
        self.settings = _load_settings()
        self.token = self.settings.client_token or ""
        self.host = "127.0.0.1"
        self.port = _select_port(self.host, requested_port)
        self.base_url = f"http://{self.host}:{self.port}"
        app_obj = _create_app(self.settings)
        import uvicorn

        config = uvicorn.Config(
            app_obj,
            host=self.host,
            port=self.port,
            log_level="error",
            access_log=False,
            loop="asyncio",
            lifespan="on",
        )
        self.server = uvicorn.Server(config)
        self.thread = threading.Thread(
            target=self.server.run,
            name="jarvis-local-server",
            daemon=True,
        )
        self.thread.start()
        if not _wait_for_server(self.host, self.port, timeout=20.0):
            self.stop()
            raise RuntimeError("The local JARVIS server did not start in time.")
        log.info("local backend ready on %s", self.base_url)

    def stop(self) -> None:
        try:
            self.server.should_exit = True
        except Exception:  # noqa: BLE001 - shutdown must never crash window close
            return
        self.thread.join(timeout=3.0)
        # Never leave the GUI process alive just because a non-daemon server thread is stuck.
        if self.thread.is_alive():
            log.warning("Local backend did not stop within 3s; forcing exit")
            os._exit(0)


def _load_settings() -> Any:
    from ..config import load_settings

    return load_settings()


def _create_app(settings: Any) -> Any:
    # Importing jarvis.api also constructs its module-level app; both share the same
    # SQLite/provider files, while this instance is the one bound by the desktop shell.
    from ..api import create_app

    return create_app(settings)


class NavRail(QWidget):
    navigate = Signal(str)

    def __init__(self, version: str = "1.0.0") -> None:
        super().__init__()
        self.setObjectName("navRail")
        self.setFixedWidth(216)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 20, 16, 18)
        layout.setSpacing(8)

        brand = QHBoxLayout()
        brand.setSpacing(10)
        mark = QLabel("J")
        mark.setObjectName("brandMark")
        mark.setFixedSize(42, 42)
        mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
        brand.addWidget(mark)
        titles = QVBoxLayout()
        titles.setSpacing(0)
        title = QLabel("JARVIS")
        title.setObjectName("brandTitle")
        titles.addWidget(title)
        caption = QLabel("LOCAL AI DESKTOP")
        caption.setObjectName("brandCaption")
        titles.addWidget(caption)
        brand.addLayout(titles)
        brand.addStretch(1)
        layout.addLayout(brand)
        layout.addSpacing(22)
        layout.addWidget(_nav_label("WORKSPACE"))

        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.buttons: dict[str, QPushButton] = {}
        for key, text in [
            ("home", "  Home"),
            ("chat", "  Chat"),
            ("memory", "  Memory"),
            ("settings", "  Settings"),
        ]:
            button = QPushButton(text)
            button.setObjectName("navButton")
            button.setCheckable(True)
            button.clicked.connect(lambda checked=False, k=key: self.navigate.emit(k))
            self.group.addButton(button)
            self.buttons[key] = button
            layout.addWidget(button)
        self.buttons["home"].setChecked(True)
        layout.addStretch(1)

        status_card = QFrame()
        status_card.setObjectName("card")
        status_layout = QVBoxLayout(status_card)
        status_layout.setContentsMargins(12, 11, 12, 11)
        status_layout.setSpacing(4)
        status_row = QHBoxLayout()
        self.status_dot = QLabel("●")
        self.status_dot.setStyleSheet("color:#2EE6A6; font-size:11px;")
        status_row.addWidget(self.status_dot)
        self.status_text = QLabel("CORE ONLINE")
        self.status_text.setStyleSheet(
            "color:#E8F1FF; font-size:9px; font-weight:700; letter-spacing:0.4px;"
        )
        status_row.addWidget(self.status_text)
        status_row.addStretch(1)
        status_layout.addLayout(status_row)
        footer = QLabel(f"v{version}  •  loopback only")
        footer.setObjectName("muted")
        footer.setStyleSheet("font-size:10px;")
        status_layout.addWidget(footer)
        layout.addWidget(status_card)

    def set_status(self, online: bool, providers: int) -> None:
        if online:
            self.status_dot.setStyleSheet("color:#2EE6A6; font-size:11px;")
            self.status_text.setText(
                f"ONLINE  •  {providers} PROVIDERS"
            )
        else:
            self.status_dot.setStyleSheet("color:#FF5C7A; font-size:11px;")
            self.status_text.setText("BACKEND OFFLINE")

    def set_active(self, name: str) -> None:
        button = self.buttons.get(name)
        if button is not None:
            button.setChecked(True)


def _nav_label(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("sectionLabel")
    label.setStyleSheet("padding-left: 6px;")
    return label


class MainWindow(QMainWindow):
    def __init__(self, api: ApiClient, backend: LocalBackend, memory_store: MemoryStore) -> None:
        super().__init__()
        self.api = api
        self.backend = backend
        self.memory_store = memory_store
        self.setWindowTitle("JARVIS")
        self.resize(1280, 780)
        self.setMinimumSize(1100, 680)
        self.setStyleSheet(APP_QSS)

        root = QWidget()
        root.setObjectName("root")
        root_layout = QHBoxLayout(root)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)
        self.setCentralWidget(root)

        version = "1.0.0"
        try:
            version = str(api.health().get("version") or version)
        except Exception:
            log.debug("initial health check failed", exc_info=True)
        self.nav = NavRail(version)
        root_layout.addWidget(self.nav)

        self.stack = QStackedWidget()
        root_layout.addWidget(self.stack, 1)
        self.skills = SkillManager(memory_store=memory_store)
        self.home_page = HomePage(memory_store)
        self.chat_page = ChatPage(api, memory_store, self.skills)
        self.memory_page = MemoryPage(memory_store)
        self.settings_page = SettingsPage(api, self.skills)
        self.pages: dict[str, QWidget] = {
            "home": self.home_page,
            "chat": self.chat_page,
            "memory": self.memory_page,
            "settings": self.settings_page,
        }
        for page in self.pages.values():
            self.stack.addWidget(page)

        self.nav.navigate.connect(self.navigate)
        self.home_page.action_requested.connect(self._home_action)
        self.chat_page.data_changed.connect(self._chat_data_changed)
        self.chat_page.memory_changed.connect(self._memory_changed)
        self.chat_page.thinking_changed.connect(self._thinking_changed)
        self.memory_page.memory_changed.connect(self._memory_changed)
        self.settings_page.providers_changed.connect(self._providers_changed)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh_status)
        self.timer.start(5000)
        self.refresh_status()
        self.chat_page.refresh_conversations()
        self.chat_page.refresh_models()
        self.settings_page.refresh_events()
        QTimer.singleShot(200, self._refresh_mcp)

    def navigate(self, name: str) -> None:
        page = self.pages.get(name)
        if page is None:
            return
        self.stack.setCurrentWidget(page)
        self.nav.set_active(name)
        if name == "chat":
            self.chat_page.refresh_conversations()
            self.chat_page.refresh_models()
            self.chat_page.input.setFocus()
        elif name == "memory":
            self.memory_page.refresh()
        elif name == "settings":
            self.settings_page.refresh_settings()
            self.settings_page.refresh_events()
            self.settings_page.refresh_mcp_ui()
        elif name == "home":
            self.refresh_status()

    def _home_action(self, action: str) -> None:
        if action == "chat":
            self.chat_page.new_conversation()
        self.navigate(action)

    def _chat_data_changed(self) -> None:
        self.refresh_status()
        self.settings_page.refresh_events()

    def _memory_changed(self) -> None:
        self.memory_page.refresh()
        self.refresh_status()

    def _thinking_changed(self, active: bool) -> None:
        self.home_page.visualizer.set_state("thinking" if active else "idle")

    def _providers_changed(self) -> None:
        self.chat_page.refresh_models()
        self.refresh_status()

    def _refresh_mcp(self) -> None:
        self.skills.refresh_mcp()
        self.settings_page.refresh_mcp_ui()

    def refresh_status(self) -> None:
        try:
            health = self.api.health()
            models = self.api.models()
            online = True
        except Exception:  # noqa: BLE001 - show offline status instead of crashing
            health = None
            models = []
            online = False
        providers = 0
        if health:
            subsystems = health.get("subsystems") or {}
            provider_info = subsystems.get("providers") or {}
            providers = int(provider_info.get("count") or 0)
        self.nav.set_status(online, providers)
        self.home_page.update_status(health, models, len(self.memory_store.load()))

    def closeEvent(self, event: QCloseEvent) -> None:
        self.timer.stop()
        self.chat_page.shutdown()
        self.skills.close()
        self.backend.stop()
        event.accept()


def main(argv: list[str] | None = None) -> int:
    del argv
    existing = QApplication.instance()
    app = existing if isinstance(existing, QApplication) else QApplication([sys.argv[0]])
    app.setApplicationName("JARVIS")
    app.setStyle("Fusion")
    app.setStyleSheet(APP_QSS)

    log_path = writable_state_dir() / "desktop.log"
    try:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        logging.basicConfig(
            filename=str(log_path),
            level=logging.INFO,
            format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        )
    except OSError:
        logging.basicConfig(level=logging.INFO)
    for noisy in ("httpx", "httpcore", "uvicorn.access", "uvicorn.error"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    backend: LocalBackend | None = None
    try:
        backend = LocalBackend()
        api = ApiClient(backend.base_url, backend.token)
        memory_store = MemoryStore()
        window = MainWindow(api, backend, memory_store)
        window.show()
        return int(app.exec())
    except (ConfigError, RuntimeError, OSError) as exc:
        log.exception("JARVIS desktop failed to start")
        QMessageBox.critical(
            None,
            "JARVIS",
            f"JARVIS could not start:\n\n{type(exc).__name__}: {exc}",
        )
        return 1
    except Exception as exc:
        log.exception("JARVIS desktop crashed during startup")
        QMessageBox.critical(
            None,
            "JARVIS",
            f"JARVIS encountered a startup error:\n\n{type(exc).__name__}: {exc}",
        )
        return 1
    finally:
        if backend is not None:
            backend.stop()
