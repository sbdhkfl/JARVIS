"""Pages for the native JARVIS desktop shell: Home, Chat, Memory and Settings."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtGui import QFont, QKeyEvent
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from .api_client import ApiClient, JarvisApiError
from .memory import CATEGORIES, MemoryStore
from .skills import SkillManager, parse_tool_call
from .vision import capture_screen_jpeg
from .visualizer import CoreVisualizer
from .voice import recognize_speech, synthesize_speech

PRESETS: dict[str, dict[str, Any]] = {
    "nvidia": {
        "name": "nvidia",
        "type": "openai_compatible",
        "base_url": "https://integrate.api.nvidia.com/v1",
        "models": ["meta/llama-3.3-70b-instruct"],
        "display_name": "NVIDIA API",
        "has_api_key": False,
    },
    "gemini": {
        "name": "gemini",
        "type": "gemini",
        "base_url": "https://generativelanguage.googleapis.com/v1beta",
        "models": ["gemini-2.5-flash", "gemini-2.0-flash"],
        "display_name": "Google Gemini API",
        "has_api_key": False,
    },
    "ollama": {
        "name": "ollama",
        "type": "openai_compatible",
        "base_url": "http://localhost:11434/v1",
        "models": ["llama3.2"],
        "display_name": "Ollama (local)",
        "has_api_key": False,
    },
    "lmstudio": {
        "name": "lmstudio",
        "type": "openai_compatible",
        "base_url": "http://localhost:1234/v1",
        "models": ["local-model"],
        "display_name": "LM Studio (local)",
        "has_api_key": False,
    },
    "custom": {
        "name": "custom",
        "type": "openai_compatible",
        "base_url": "",
        "models": [],
        "display_name": "Custom provider",
        "has_api_key": False,
    },
}


def _muted(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("muted")
    label.setWordWrap(True)
    return label


def _section_title(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("sectionLabel")
    return label


class ComposerEdit(QTextEdit):
    submitted = Signal()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not (
            event.modifiers() & Qt.KeyboardModifier.ShiftModifier
        ):
            event.accept()
            self.submitted.emit()
            return
        super().keyPressEvent(event)


class SpeakWorker(QThread):
    def __init__(self, text: str) -> None:
        super().__init__()
        self.text = text

    def run(self) -> None:
        synthesize_speech(self.text)


class ListenWorker(QThread):
    completed = Signal(bool, str)

    def __init__(self) -> None:
        super().__init__()

    def run(self) -> None:
        ok, message = recognize_speech()
        self.completed.emit(ok, message)


class HomePage(QWidget):
    action_requested = Signal(str)

    def __init__(self, memory_store: MemoryStore) -> None:
        super().__init__()
        self.memory_store = memory_store
        layout = QVBoxLayout(self)
        layout.setContentsMargins(40, 32, 40, 32)
        layout.setSpacing(20)

        header = QHBoxLayout()
        title_box = QVBoxLayout()
        title_box.setSpacing(2)
        hour = datetime.now().hour
        greeting = "Good morning" if hour < 12 else "Good evening" if hour >= 18 else "Good afternoon"
        title = QLabel(f"{greeting}.")
        title.setObjectName("pageTitle")
        title_box.addWidget(title)
        subtitle = _muted("Your private, local-first AI assistant. Pick up where you left off.")
        title_box.addWidget(subtitle)
        header.addLayout(title_box)
        header.addStretch(1)
        status_pill = QLabel("LOCAL  •  LOOPBACK ONLY")
        status_pill.setObjectName("muted")
        status_pill.setStyleSheet(
            "color:#2EE6A6; border:1px solid #1D4B43; background:#0B1C1B;"
            "border-radius:14px; padding:7px 12px; font-size:10px; font-weight:700;"
            "letter-spacing:1px;"
        )
        header.addWidget(status_pill, 0, Qt.AlignmentFlag.AlignTop)
        layout.addLayout(header)

        hero = QFrame()
        hero.setObjectName("heroCard")
        hero_layout = QVBoxLayout(hero)
        hero_layout.setContentsMargins(24, 16, 24, 20)
        hero_layout.setSpacing(8)
        self.visualizer = CoreVisualizer()
        self.visualizer.setMinimumHeight(330)
        hero_layout.addWidget(self.visualizer, 1, Qt.AlignmentFlag.AlignHCenter)
        hero_title = QLabel("JARVIS is ready.")
        hero_title.setObjectName("heroTitle")
        hero_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hero_layout.addWidget(hero_title)
        hero_sub = QLabel("Talk, see your screen, use skills and MCP tools. Local-first and private.")
        hero_sub.setObjectName("heroSubtitle")
        hero_sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hero_sub.setWordWrap(True)
        hero_layout.addWidget(hero_sub)
        layout.addWidget(hero, 1)

        quick_row = QHBoxLayout()
        quick_row.setSpacing(14)
        quick_row.addWidget(
            self._quick_card(
                "Start a chat",
                "Talk or type, share your screen, use skills and stream answers.",
                "chat",
                "Open chat",
            )
        )
        quick_row.addWidget(
            self._quick_card(
                "Connect AI",
                "NVIDIA, Gemini, Ollama, LM Studio, MCP servers and skills.",
                "settings",
                "Configure providers",
            )
        )
        quick_row.addWidget(
            self._quick_card(
                "Memory vault",
                "Save facts and preferences that follow you across chats.",
                "memory",
                "Open memory",
            )
        )
        layout.addLayout(quick_row)

        self.status_row = QLabel("Checking local engine...")
        self.status_row.setObjectName("muted")
        layout.addWidget(self.status_row)

    def _quick_card(self, title: str, body: str, action: str, button_text: str) -> QFrame:
        card = QFrame()
        card.setObjectName("card")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(18, 16, 18, 16)
        card_layout.setSpacing(7)
        title_label = QLabel(title)
        title_label.setStyleSheet("font-size:15px; font-weight:700;")
        card_layout.addWidget(title_label)
        body_label = _muted(body)
        card_layout.addWidget(body_label, 1)
        button = QPushButton(button_text)
        button.setObjectName("chip")
        button.clicked.connect(lambda: self.action_requested.emit(action))
        card_layout.addWidget(button, 0, Qt.AlignmentFlag.AlignLeft)
        return card

    def update_status(
        self,
        health: dict[str, Any] | None,
        models: list[dict[str, Any]],
        memory_count: int,
    ) -> None:
        provider_count = 0
        storage = "unknown"
        version = "?"
        if health:
            subsystems = health.get("subsystems") or {}
            providers = subsystems.get("providers") or {}
            storage_info = subsystems.get("storage") or {}
            provider_count = int(providers.get("count") or 0)
            storage = str(storage_info.get("status") or "unknown")
            version = str(health.get("version") or "?")
        if provider_count == 0:
            message = (
                f"Engine v{version}  •  storage {storage}  •  no providers configured yet "
                f"— open Connect AI to add one.  •  {memory_count} memory item(s)."
            )
        else:
            model_count = len(models)
            message = (
                f"Engine v{version}  •  storage {storage}  •  {provider_count} provider(s), "
                f"{model_count} model(s) ready  •  {memory_count} memory item(s)."
            )
        self.status_row.setText(message)

    def refresh_memory_count(self) -> None:
        self.memory_label_update()

    def memory_label_update(self) -> None:
        pass


class ChatWorker(QThread):
    delta = Signal(str)
    completed = Signal(dict)
    failed = Signal(str)
    started = Signal(str)

    def __init__(
        self,
        api: ApiClient,
        messages: list[dict[str, Any]],
        provider_id: str | None,
        model_id: str | None,
        stream: bool,
    ) -> None:
        super().__init__()
        self.api = api
        self.messages = messages
        self.provider_id = provider_id
        self.model_id = model_id
        self.stream = stream

    def run(self) -> None:
        try:
            run = self.api.start_run(
                self.messages,
                provider_id=self.provider_id,
                model_id=self.model_id,
                stream=self.stream,
            )
            run_id = str(run.get("run_id") or "")
            if run_id:
                self.started.emit(run_id)
            events_url = str(run.get("events_url") or "")
            if not events_url:
                self.failed.emit("The local engine did not return a run stream.")
                return
            final = self.api.stream_run(events_url, self.delta.emit)
            self.completed.emit(final)
        except JarvisApiError as exc:
            self.failed.emit(str(exc))
        except Exception as exc:  # noqa: BLE001 - surface worker failure in UI
            self.failed.emit(f"Unexpected error: {type(exc).__name__}: {exc}")


class ChatPage(QWidget):
    data_changed = Signal()
    memory_changed = Signal()
    thinking_changed = Signal(bool)

    def __init__(
        self,
        api: ApiClient,
        memory_store: MemoryStore,
        skills: SkillManager | None = None,
    ) -> None:
        super().__init__()
        self.api = api
        self.memory_store = memory_store
        self.skills = skills or SkillManager(memory_store=memory_store)
        self.skills.approval_callback = self._approve_tool
        self.session_id: str | None = None
        self.messages: list[dict[str, Any]] = []
        self.worker: ChatWorker | None = None
        self.current_run_id: str | None = None
        self.assistant_bubble: QLabel | None = None
        self.assistant_frame: QFrame | None = None
        self.assistant_text = ""
        self.busy = False
        self.empty_widget: QLabel | None = None
        self.listen_worker: ListenWorker | None = None
        self.speak_workers: list[SpeakWorker] = []
        self.pending_payload: list[dict[str, Any]] = []
        self.tool_depth = 0
        self.active_provider_id: str | None = None
        self.active_model_id: str | None = None

        root = QHBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 24)
        root.setSpacing(18)

        # Conversation drawer.
        drawer = QFrame()
        drawer.setObjectName("card")
        drawer.setFixedWidth(238)
        drawer_layout = QVBoxLayout(drawer)
        drawer_layout.setContentsMargins(12, 14, 12, 12)
        drawer_layout.setSpacing(8)
        drawer_layout.addWidget(_section_title("CONVERSATIONS"))
        new_button = QPushButton("+  New chat")
        new_button.setObjectName("primary")
        new_button.clicked.connect(self.new_conversation)
        drawer_layout.addWidget(new_button)
        self.conversation_list = QListWidget()
        self.conversation_list.currentItemChanged.connect(self._conversation_selected)
        drawer_layout.addWidget(self.conversation_list, 1)
        delete_button = QPushButton("Delete selected")
        delete_button.setObjectName("ghost")
        delete_button.clicked.connect(self.delete_selected_conversation)
        drawer_layout.addWidget(delete_button)
        root.addWidget(drawer)

        # Chat workspace.
        workspace = QVBoxLayout()
        workspace.setSpacing(12)
        top = QHBoxLayout()
        title = QLabel("Chat")
        title.setObjectName("pageTitle")
        top.addWidget(title)
        top.addStretch(1)
        model_label = QLabel("Model")
        model_label.setObjectName("muted")
        top.addWidget(model_label)
        self.model_select = QComboBox()
        self.model_select.setMinimumWidth(245)
        top.addWidget(self.model_select)
        self.stream_check = QCheckBox("Stream")
        self.stream_check.setChecked(True)
        top.addWidget(self.stream_check)
        self.stop_button = QPushButton("Stop")
        self.stop_button.setObjectName("danger")
        self.stop_button.setEnabled(False)
        self.stop_button.clicked.connect(self.stop_generation)
        top.addWidget(self.stop_button)
        workspace.addLayout(top)

        subtitle = _muted(
            "Messages stay on this machine. Talk, see your screen, or let JARVIS use skills - "
            "every skill action asks your permission first."
        )
        workspace.addWidget(subtitle)

        tools_row = QHBoxLayout()
        tools_row.setSpacing(12)
        self.screen_check = QCheckBox("See screen")
        self.screen_check.setToolTip("Attach a screenshot of the primary screen to your message.")
        tools_row.addWidget(self.screen_check)
        self.skills_check = QCheckBox("Skills")
        self.skills_check.setChecked(True)
        self.skills_check.setToolTip(
            "Let JARVIS use built-in tools and MCP servers. Every action asks permission first."
        )
        self.skills_check.toggled.connect(self._skills_toggled)
        tools_row.addWidget(self.skills_check)
        self.speak_check = QCheckBox("Speak replies")
        self.speak_check.setChecked(True)
        self.speak_check.setToolTip("Read final assistant replies aloud with the Windows desktop voice.")
        tools_row.addWidget(self.speak_check)
        self.talk_button = QPushButton("Talk")
        self.talk_button.setObjectName("chip")
        self.talk_button.setToolTip("Push to talk: listen to your microphone and send the phrase.")
        self.talk_button.clicked.connect(self.start_listening)
        tools_row.addWidget(self.talk_button)
        self.listen_hint = QLabel("")
        self.listen_hint.setObjectName("muted")
        self.listen_hint.setStyleSheet("font-size:11px;")
        tools_row.addWidget(self.listen_hint, 1)
        workspace.addLayout(tools_row)

        self.messages_area = QScrollArea()
        self.messages_area.setWidgetResizable(True)
        self.messages_area.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.messages_container = QWidget()
        self.messages_layout = QVBoxLayout(self.messages_container)
        self.messages_layout.setContentsMargins(2, 4, 12, 4)
        self.messages_layout.setSpacing(12)
        self.messages_layout.addStretch(1)
        self.messages_area.setWidget(self.messages_container)
        workspace.addWidget(self.messages_area, 1)

        composer_frame = QFrame()
        composer_frame.setObjectName("card")
        composer_layout = QHBoxLayout(composer_frame)
        composer_layout.setContentsMargins(12, 10, 12, 10)
        composer_layout.setSpacing(10)
        self.input = ComposerEdit()
        self.input.setPlaceholderText("Message JARVIS...  (Enter to send, Shift+Enter for newline)")
        self.input.setFixedHeight(66)
        self.input.submitted.connect(self.send_message)
        self._add_empty_state()
        composer_layout.addWidget(self.input, 1)
        self.send_button = QPushButton("Send")
        self.send_button.setObjectName("primary")
        self.send_button.setFixedWidth(96)
        self.send_button.clicked.connect(self.send_message)
        composer_layout.addWidget(self.send_button)
        workspace.addWidget(composer_frame)
        root.addLayout(workspace, 1)

    # ---------------------------------------------------------------- conversations
    def new_conversation(self) -> None:
        if self.busy:
            return
        self.session_id = None
        self.messages = []
        self._clear_messages()
        self._add_empty_state()
        self.conversation_list.setCurrentRow(-1)
        self.input.setFocus()

    def refresh_conversations(self) -> None:
        try:
            items = self.api.conversations()
        except JarvisApiError:
            return
        self.conversation_list.blockSignals(True)
        self.conversation_list.clear()
        selected_row = -1
        for row, item in enumerate(items):
            session_id = str(item.get("session_id") or "")
            title = str(item.get("title") or f"Conversation {session_id[:8]}")
            entry = QListWidgetItem(title)
            entry.setData(Qt.ItemDataRole.UserRole, session_id)
            entry.setToolTip(title)
            self.conversation_list.addItem(entry)
            if session_id == self.session_id:
                selected_row = row
        if selected_row >= 0:
            self.conversation_list.setCurrentRow(selected_row)
        self.conversation_list.blockSignals(False)

    def _conversation_selected(
        self, current: QListWidgetItem | None, previous: QListWidgetItem | None
    ) -> None:
        del previous
        if self.busy or current is None:
            return
        session_id = str(current.data(Qt.ItemDataRole.UserRole) or "")
        if not session_id or session_id == self.session_id:
            return
        try:
            session = self.api.conversation(session_id)
        except JarvisApiError as exc:
            self._append_system_note(f"Could not load conversation: {exc}", error=True)
            return
        self.session_id = session_id
        self.messages = [
            {"role": str(message.get("role") or "assistant"), "content": str(message.get("content") or "")}
            for message in session.get("messages") or []
            if message.get("role") in {"user", "assistant"}
        ]
        self._render_messages()

    def delete_selected_conversation(self) -> None:
        if self.busy:
            return
        item = self.conversation_list.currentItem()
        if item is None:
            self._append_system_note("Select a conversation to delete.")
            return
        session_id = str(item.data(Qt.ItemDataRole.UserRole) or "")
        if not session_id:
            return
        if (
            QMessageBox.question(
                self,
                "Delete conversation",
                "Delete this conversation and its messages?",
            )
            != QMessageBox.StandardButton.Yes
        ):
            return
        try:
            self.api.delete_conversation(session_id)
        except JarvisApiError as exc:
            self._append_system_note(str(exc), error=True)
            return
        if self.session_id == session_id:
            self.new_conversation()
        self.refresh_conversations()
        self.data_changed.emit()

    # ---------------------------------------------------------------- bubbles
    def _clear_messages(self) -> None:
        while self.messages_layout.count():
            item = self.messages_layout.takeAt(0)
            if item is None:
                continue
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self.messages_layout.addStretch(1)
        self.assistant_bubble = None
        self.assistant_frame = None
        self.empty_widget = None

    def _render_messages(self) -> None:
        self._clear_messages()
        if not self.messages:
            self._add_empty_state()
            return
        for message in self.messages:
            self._add_bubble(message["role"], message["content"])

    def _add_empty_state(self) -> None:
        empty = QLabel(
            "No messages yet.\nAsk something below, or open Settings to connect NVIDIA, "
            "Gemini, Ollama or LM Studio."
        )
        empty.setObjectName("muted")
        empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty.setWordWrap(True)
        empty.setStyleSheet("padding: 70px 20px; font-size: 13px;")
        self.empty_widget = empty
        self.messages_layout.insertWidget(self.messages_layout.count() - 1, empty)

    def _add_bubble(self, role: str, content: str, error: bool = False) -> QLabel:
        if self.empty_widget is not None:
            self.empty_widget.setParent(None)
            self.empty_widget.deleteLater()
            self.empty_widget = None
        if role == "user":
            frame_name = "bubbleUser"
            align = Qt.AlignmentFlag.AlignRight
        elif error:
            frame_name = "bubbleError"
            align = Qt.AlignmentFlag.AlignLeft
        else:
            frame_name = "bubbleAssistant"
            align = Qt.AlignmentFlag.AlignLeft
        outer = QWidget()
        outer_layout = QHBoxLayout(outer)
        outer_layout.setContentsMargins(0, 0, 0, 0)
        frame = QFrame()
        frame.setObjectName(frame_name)
        frame.setMaximumWidth(740)
        frame_layout = QVBoxLayout(frame)
        frame_layout.setContentsMargins(14, 10, 14, 10)
        frame_layout.setSpacing(4)
        text = QLabel(content)
        text.setObjectName("bubbleText")
        text.setWordWrap(True)
        text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        text.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        frame_layout.addWidget(text)
        meta = QLabel("JARVIS" if role != "user" else "You")
        meta.setObjectName("bubbleMeta")
        frame_layout.addWidget(meta)
        outer_layout.addWidget(frame)
        outer_layout.setAlignment(frame, align)
        self.messages_layout.insertWidget(self.messages_layout.count() - 1, outer)
        self._scroll_to_bottom()
        return text

    def _append_system_note(self, text: str, error: bool = False) -> None:
        self._add_bubble("assistant", text, error=error)

    def _scroll_to_bottom(self) -> None:
        from PySide6.QtCore import QTimer

        QTimer.singleShot(
            30,
            lambda: self.messages_area.verticalScrollBar().setValue(
                self.messages_area.verticalScrollBar().maximum()
            ),
        )

    # ---------------------------------------------------------------- models
    def refresh_models(self) -> None:
        previous = self.model_select.currentData()
        try:
            models = self.api.models()
        except JarvisApiError:
            models = []
        self.model_select.blockSignals(True)
        self.model_select.clear()
        self.model_select.addItem("Auto (default model)", None)
        for model in models:
            provider_id = str(model.get("provider_id") or "")
            model_id = str(model.get("model_id") or "")
            if not provider_id or not model_id:
                continue
            caps = model.get("capabilities") or {}
            streaming = caps.get("streaming") if isinstance(caps, dict) else None
            vision = caps.get("vision") if isinstance(caps, dict) else None
            suffix = "  •  stream" if isinstance(streaming, dict) and streaming.get("supported") else ""
            if isinstance(vision, dict) and vision.get("supported"):
                suffix += "  •  vision"
            self.model_select.addItem(f"{provider_id} / {model_id}{suffix}", (provider_id, model_id))
        if previous is not None:
            for index in range(self.model_select.count()):
                if self.model_select.itemData(index) == previous:
                    self.model_select.setCurrentIndex(index)
                    break
        self.model_select.blockSignals(False)

    # ---------------------------------------------------------------- voice/skills controls
    def _skills_toggled(self, checked: bool) -> None:
        self.skills.enabled = checked

    def start_listening(self) -> None:
        if self.busy or (self.listen_worker is not None and self.listen_worker.isRunning()):
            return
        self.talk_button.setEnabled(False)
        self.talk_button.setText("Listening...")
        self.listen_hint.setText("Speak now - listening for up to 10 seconds...")
        worker = ListenWorker()
        self.listen_worker = worker
        worker.completed.connect(self._on_listen_completed)
        worker.finished.connect(lambda w=worker: self._listen_finished(w))
        worker.start()

    def _on_listen_completed(self, ok: bool, message: str) -> None:
        self.talk_button.setText("Talk")
        self.talk_button.setEnabled(not self.busy)
        if not ok:
            self.listen_hint.setText(message[:160])
            return
        if self.busy:
            self.input.setPlainText(message)
            self.listen_hint.setText("Heard while busy - placed in the composer.")
            return
        self.listen_hint.setText(f"Heard: {message[:80]}")
        self.input.setPlainText(message)
        self.send_message()

    def _listen_finished(self, worker: ListenWorker) -> None:
        if self.listen_worker is worker:
            self.listen_worker = None
        worker.deleteLater()
        self.talk_button.setText("Talk")
        self.talk_button.setEnabled(not self.busy)

    def _approve_tool(
        self, name: str, description: str, arguments: dict[str, Any]
    ) -> bool:
        details = json.dumps(arguments, ensure_ascii=False, indent=2)
        if len(details) > 1400:
            details = details[:1400] + "\n..."
        box = QMessageBox(self)
        box.setWindowTitle("JARVIS skill permission")
        box.setIcon(QMessageBox.Icon.Question)
        box.setText(f"Allow JARVIS to use this skill?\n\n{name}")
        box.setInformativeText(
            f"{description}\n\nArguments:\n{details}\n\n"
            "Every skill action needs your approval. Allow this one action?"
        )
        allow = box.addButton("Allow once", QMessageBox.ButtonRole.AcceptRole)
        deny = box.addButton("Deny", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(deny)
        box.exec()
        return box.clickedButton() is allow

    def _speak(self, text: str) -> None:
        clean = text.strip()
        if not clean:
            return
        if any(worker.isRunning() for worker in self.speak_workers):
            return
        worker = SpeakWorker(clean[:3000])
        self.speak_workers.append(worker)
        worker.finished.connect(lambda w=worker: self._speak_finished(w))
        worker.start()

    def _speak_finished(self, worker: SpeakWorker) -> None:
        if worker in self.speak_workers:
            self.speak_workers.remove(worker)
        worker.deleteLater()

    # ---------------------------------------------------------------- sending
    def send_message(self) -> None:
        if self.busy:
            return
        text = self.input.toPlainText().strip()
        if not text:
            return
        self.input.clear()
        lower = text.lower()
        if lower.startswith("remember:"):
            self._store_remember(text.split(":", 1)[1].strip())
            return
        self._send_to_model(text)

    def _store_remember(self, fact: str) -> None:
        if not fact:
            self._append_system_note("Usage: remember: <fact to keep in memory>")
            return
        self.memory_store.add(fact, "general")
        self._ensure_conversation(text=fact)
        self._append_message("user", f"remember: {fact}")
        reply = f"Saved to memory: {fact}"
        self._append_message("assistant", reply)
        self.memory_changed.emit()
        self.data_changed.emit()

    def _ensure_conversation(self, text: str) -> None:
        if self.session_id is not None:
            return
        title = text.strip().replace("\n", " ")[:60] or "New conversation"
        session = self.api.create_conversation(title)
        self.session_id = str(session.get("session_id") or "")
        if not self.session_id:
            raise JarvisApiError("Could not create a conversation")
        self.refresh_conversations()

    def _append_message(self, role: str, content: str) -> None:
        if self.session_id is None:
            self._ensure_conversation(content)
        if self.session_id:
            try:
                self.api.add_message(self.session_id, role, content)
            except JarvisApiError:
                pass
        self.messages.append({"role": role, "content": content})
        self._add_bubble(role, content)
        self.refresh_conversations()

    def _send_to_model(self, text: str) -> None:
        image: dict[str, str] | None = None
        if self.screen_check.isChecked():
            try:
                image = capture_screen_jpeg()
                self.listen_hint.setText("Screen attached to this message.")
            except Exception as exc:  # noqa: BLE001 - screen capture may be denied by the OS
                self.listen_hint.setText(f"Screen capture failed: {exc}")
        try:
            if self.session_id is None and self.messages:
                self.messages = []
            self._ensure_conversation(text)
        except JarvisApiError as exc:
            self._append_system_note(str(exc), error=True)
            return
        if self.session_id is None:
            return
        if self.empty_widget is not None:
            # Remove the placeholder as soon as the first message starts.
            self._clear_messages()
        try:
            self.api.add_message(self.session_id, "user", text)
        except JarvisApiError:
            pass
        self.messages.append({"role": "user", "content": text})
        display = text + ("\n\n[Screen attached]" if image else "")
        self._add_bubble("user", display)
        self.refresh_conversations()

        self.assistant_text = ""
        self.assistant_bubble = self._add_bubble("assistant", "Thinking...")
        self._set_busy(True)
        self.thinking_changed.emit(True)

        system_parts: list[str] = []
        memory_prompt = self.memory_store.system_prompt()
        if memory_prompt:
            system_parts.append(memory_prompt)
        if self.skills_check.isChecked():
            tool_prompt = self.skills.tool_prompt()
            if tool_prompt:
                system_parts.append(tool_prompt)
        payload_messages: list[dict[str, Any]] = []
        if system_parts:
            payload_messages.append({"role": "system", "content": "\n\n".join(system_parts)})
        payload_messages.extend(dict(item) for item in self.messages[-40:])
        if image:
            for item in reversed(payload_messages):
                if item.get("role") == "user":
                    item["images"] = [image]
                    break
        selected = self.model_select.currentData()
        self.active_provider_id = None
        self.active_model_id = None
        if isinstance(selected, tuple) and len(selected) == 2:
            self.active_provider_id = str(selected[0])
            self.active_model_id = str(selected[1])
        self.tool_depth = 0
        self.pending_payload = payload_messages
        self._launch_worker(payload_messages)

    def _launch_worker(self, payload_messages: list[dict[str, Any]]) -> None:
        worker = ChatWorker(
            self.api,
            payload_messages,
            self.active_provider_id,
            self.active_model_id,
            self.stream_check.isChecked(),
        )
        self.worker = worker
        worker.delta.connect(self._on_delta)
        worker.started.connect(self._on_run_started)
        worker.completed.connect(self._on_completed)
        worker.failed.connect(self._on_failed)
        worker.finished.connect(lambda w=worker: self._worker_finished(w))
        worker.start()

    def _set_busy(self, busy: bool) -> None:
        self.busy = busy
        self.send_button.setEnabled(not busy)
        self.stop_button.setEnabled(busy)
        self.input.setEnabled(not busy)
        self.model_select.setEnabled(not busy)
        self.stream_check.setEnabled(not busy)
        self.talk_button.setEnabled(not busy and self.listen_worker is None)

    def _on_run_started(self, run_id: str) -> None:
        self.current_run_id = run_id

    def _on_delta(self, delta: str) -> None:
        self.assistant_text += delta
        if self.assistant_bubble is not None:
            self.assistant_bubble.setText(self.assistant_text)
            self._scroll_to_bottom()

    def _on_completed(self, run: dict[str, Any]) -> None:
        state = str(run.get("state") or "")
        raw_result = run.get("result")
        raw_error = run.get("error")
        result: dict[str, Any] = raw_result if isinstance(raw_result, dict) else {}
        error: dict[str, Any] = raw_error if isinstance(raw_error, dict) else {}
        content = ""
        if state == "succeeded" and result:
            content = str(result.get("content") or self.assistant_text)
            if self.skills_check.isChecked() and self.tool_depth < 4:
                call = parse_tool_call(content)
                if call is not None and self.skills.has_tool(str(call["tool"])):
                    self._handle_tool_call(content, call)
                    return
        elif state == "cancelled":
            content = self.assistant_text or "Generation stopped."
        else:
            partial = str(error.get("partial_content") or self.assistant_text or "")
            message = str(error.get("message") or "The model request failed.")
            content = (partial + "\n\n" if partial else "") + f"Error: {message}"
            self._show_assistant_error(content)
            self._finish_assistant(content, persist=False)
            return
        if self.assistant_bubble is not None:
            self.assistant_bubble.setText(content)
        self._finish_assistant(content, persist=True)

    def _show_assistant_error(self, content: str) -> None:
        if self.assistant_bubble is None:
            return
        self.assistant_bubble.setText(content)
        frame = self.assistant_bubble.parentWidget()
        if isinstance(frame, QFrame):
            frame.setObjectName("bubbleError")
            frame.style().unpolish(frame)
            frame.style().polish(frame)

    def _handle_tool_call(self, raw_content: str, call: dict[str, Any]) -> None:
        name = str(call["tool"])
        arguments = call.get("arguments")
        args = arguments if isinstance(arguments, dict) else {}
        if self.assistant_bubble is not None:
            self.assistant_bubble.setText(f"Using skill: {name}...")
            self._scroll_to_bottom()
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            result = self.skills.execute(name, args)
        finally:
            QApplication.restoreOverrideCursor()
        if len(result) > 12000:
            result = result[:12000] + "\n...[truncated]"
        self.tool_depth += 1
        self.assistant_text = ""
        if self.assistant_bubble is not None:
            self.assistant_bubble.setText(f"Skill {name} finished. Thinking...")
        self.pending_payload = [
            *self.pending_payload,
            {"role": "assistant", "content": raw_content},
            {
                "role": "user",
                "content": (
                    f"Tool result for {name}:\n{result}\n\n"
                    "Answer the user's request using this result. If another skill is truly "
                    "needed, reply with only the JSON tool call."
                ),
            },
        ]
        # The previous worker is still unwinding on its QThread; start the follow-up once it
        # has fully finished so it cannot overwrite the new worker reference.
        QTimer.singleShot(0, self._launch_after_tool)

    def _launch_after_tool(self) -> None:
        if not self.busy or not self.pending_payload:
            return
        worker = self.worker
        if worker is not None and (worker.isRunning() or not worker.isFinished()):
            QTimer.singleShot(50, self._launch_after_tool)
            return
        self._launch_worker(self.pending_payload)

    def _on_failed(self, message: str) -> None:
        hint = message
        if "provider" in message.lower() and "configured" in message.lower():
            hint = (
                "No AI provider is configured yet. Open Settings → AI Providers to add "
                "NVIDIA API, Google Gemini, Ollama or LM Studio."
            )
        self._show_assistant_error(f"Error: {hint}")
        self._set_busy(False)
        self.thinking_changed.emit(False)

    def _finish_assistant(self, content: str, persist: bool) -> None:
        clean = content.strip()
        if persist and clean and self.session_id:
            try:
                self.api.add_message(self.session_id, "assistant", clean)
            except JarvisApiError:
                pass
            self.messages.append({"role": "assistant", "content": clean})
            if self.speak_check.isChecked():
                self._speak(clean)
        self.pending_payload = []
        self.tool_depth = 0
        self.refresh_conversations()
        self.data_changed.emit()
        self._set_busy(False)
        self.thinking_changed.emit(False)

    def _worker_finished(self, worker: ChatWorker) -> None:
        if self.worker is worker:
            self.worker = None
            self.current_run_id = None
        worker.deleteLater()

    def stop_generation(self) -> None:
        if self.current_run_id:
            try:
                self.api.cancel_run(self.current_run_id)
            except JarvisApiError as exc:
                self._append_system_note(f"Could not cancel: {exc}", error=True)

    def shutdown(self) -> None:
        if self.current_run_id:
            try:
                self.api.cancel_run(self.current_run_id)
            except JarvisApiError:
                pass
        if self.worker is not None:
            self.worker.wait(1500)
        for worker_thread in [self.listen_worker, *self.speak_workers]:
            if worker_thread is not None and worker_thread.isRunning():
                worker_thread.wait(1500)
                if worker_thread.isRunning():
                    worker_thread.terminate()
                    worker_thread.wait(500)


class MemoryPage(QWidget):
    memory_changed = Signal()

    def __init__(self, memory_store: MemoryStore) -> None:
        super().__init__()
        self.memory_store = memory_store
        self.search_text = ""
        layout = QVBoxLayout(self)
        layout.setContentsMargins(40, 32, 40, 32)
        layout.setSpacing(14)
        title = QLabel("Memory Vault")
        title.setObjectName("pageTitle")
        layout.addWidget(title)
        layout.addWidget(
            _muted(
                "Facts and preferences saved here are injected into your desktop chats. "
                "Use remember: <fact> in chat for quick capture."
            )
        )
        add_row = QHBoxLayout()
        add_row.setSpacing(8)
        self.text_input = QLineEdit()
        self.text_input.setPlaceholderText("Add a fact or preference...")
        self.text_input.returnPressed.connect(self.add_memory)
        add_row.addWidget(self.text_input, 1)
        self.category_select = QComboBox()
        for category in CATEGORIES:
            self.category_select.addItem(category.capitalize(), category)
        add_row.addWidget(self.category_select)
        add_button = QPushButton("Add memory")
        add_button.setObjectName("primary")
        add_button.clicked.connect(self.add_memory)
        add_row.addWidget(add_button)
        layout.addLayout(add_row)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search memories...")
        self.search.textChanged.connect(self._search_changed)
        layout.addWidget(self.search)
        self.count_label = _muted("")
        layout.addWidget(self.count_label)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        self.list_container = QWidget()
        self.list_layout = QVBoxLayout(self.list_container)
        self.list_layout.setContentsMargins(0, 0, 8, 0)
        self.list_layout.setSpacing(10)
        self.list_layout.addStretch(1)
        scroll.setWidget(self.list_container)
        layout.addWidget(scroll, 1)
        self.refresh()

    def _search_changed(self, text: str) -> None:
        self.search_text = text.strip().lower()
        self.refresh()

    def add_memory(self) -> None:
        text = self.text_input.text().strip()
        if not text:
            return
        self.memory_store.add(text, str(self.category_select.currentData() or "general"))
        self.text_input.clear()
        self.refresh()
        self.memory_changed.emit()

    def refresh(self) -> None:
        while self.list_layout.count():
            item = self.list_layout.takeAt(0)
            if item is None:
                continue
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        items = self.memory_store.load()
        filtered = [
            item
            for item in items
            if not self.search_text
            or self.search_text in item["text"].lower()
            or self.search_text in item["category"].lower()
        ]
        self.count_label.setText(
            f"{len(items)} saved  •  {sum(1 for i in items if i.get('active'))} active"
        )
        if not filtered:
            empty = _muted("No memories yet. Add one above or type remember: in chat.")
            empty.setStyleSheet("padding: 30px;")
            self.list_layout.addWidget(empty)
        for memory in filtered:
            self.list_layout.addWidget(self._memory_card(memory))
        self.list_layout.addStretch(1)

    def _memory_card(self, memory: dict[str, Any]) -> QFrame:
        card = QFrame()
        card.setObjectName("card")
        card_layout = QHBoxLayout(card)
        card_layout.setContentsMargins(14, 12, 14, 12)
        card_layout.setSpacing(10)
        active = QCheckBox()
        active.setChecked(bool(memory.get("active")))
        active.setToolTip("Include in chat context")
        active.toggled.connect(
            lambda checked, mid=str(memory["id"]): self._toggle(mid, checked)
        )
        card_layout.addWidget(active, 0, Qt.AlignmentFlag.AlignTop)
        body = QVBoxLayout()
        body.setSpacing(4)
        text = QLabel(str(memory["text"]))
        text.setWordWrap(True)
        text.setStyleSheet("font-size: 13px;")
        text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        body.addWidget(text)
        meta = QLabel(f"{str(memory['category']).upper()}  •  {str(memory['created_at'])[:10]}")
        meta.setObjectName("muted")
        meta.setStyleSheet("font-size: 10px; letter-spacing: 0.6px;")
        body.addWidget(meta)
        card_layout.addLayout(body, 1)
        delete = QPushButton("Delete")
        delete.setObjectName("ghost")
        delete.clicked.connect(lambda: self._delete(str(memory["id"])))
        card_layout.addWidget(delete, 0, Qt.AlignmentFlag.AlignTop)
        return card

    def _toggle(self, memory_id: str, active: bool) -> None:
        self.memory_store.set_active(memory_id, active)
        self.refresh()
        self.memory_changed.emit()

    def _delete(self, memory_id: str) -> None:
        self.memory_store.delete(memory_id)
        self.refresh()
        self.memory_changed.emit()


class ProviderCard(QFrame):
    remove_requested = Signal(object)

    def __init__(self, data: dict[str, Any]) -> None:
        super().__init__()
        self.setObjectName("card")
        self.has_api_key = bool(data.get("has_api_key"))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(6)
        head = QHBoxLayout()
        title = QLabel(str(data.get("display_name") or data.get("name") or "Provider"))
        title.setStyleSheet("font-size: 14px; font-weight: 700;")
        head.addWidget(title)
        head.addStretch(1)
        if self.has_api_key:
            saved = QLabel("KEY SAVED")
            saved.setStyleSheet("color:#2EE6A6; font-size:10px; font-weight:700;")
            head.addWidget(saved)
        remove = QPushButton("Remove")
        remove.setObjectName("ghost")
        remove.clicked.connect(lambda: self.remove_requested.emit(self))
        head.addWidget(remove)
        layout.addLayout(head)

        def add_field(label_text: str, value: str, password: bool = False) -> QLineEdit:
            label = QLabel(label_text)
            label.setObjectName("muted")
            layout.addWidget(label)
            edit = QLineEdit(value)
            if password:
                edit.setEchoMode(QLineEdit.EchoMode.Password)
            layout.addWidget(edit)
            return edit

        self.name_edit = add_field("Name", str(data.get("name") or ""))
        type_label = QLabel("Adapter type")
        type_label.setObjectName("muted")
        layout.addWidget(type_label)
        self.type_select = QComboBox()
        self.type_select.addItem("OpenAI-compatible (NVIDIA, Ollama, LM Studio, vLLM)", "openai_compatible")
        self.type_select.addItem("Google Gemini native API", "gemini")
        current_type = str(data.get("type") or "openai_compatible")
        index = self.type_select.findData(current_type)
        if index >= 0:
            self.type_select.setCurrentIndex(index)
        layout.addWidget(self.type_select)
        self.base_edit = add_field("Base URL", str(data.get("base_url") or ""))
        self.key_edit = add_field(
            "API key (leave blank to keep the saved key)" if self.has_api_key else "API key",
            "",
            password=True,
        )
        self.key_edit.setPlaceholderText("Saved locally" if self.has_api_key else "Paste API key")
        self.clear_check = QCheckBox("Clear saved API key")
        self.clear_check.setVisible(self.has_api_key)
        layout.addWidget(self.clear_check)
        self.models_edit = add_field(
            "Models (comma-separated)", ", ".join(str(m) for m in data.get("models") or [])
        )
        self.display_edit = add_field(
            "Display name (optional)", str(data.get("display_name") or "")
        )

    def value(self) -> dict[str, Any]:
        result: dict[str, Any] = {
            "name": self.name_edit.text().strip(),
            "type": str(self.type_select.currentData() or "openai_compatible"),
            "base_url": self.base_edit.text().strip(),
            "models": [
                item.strip()
                for item in self.models_edit.text().split(",")
                if item.strip()
            ],
        }
        display = self.display_edit.text().strip()
        if display:
            result["display_name"] = display
        key = self.key_edit.text().strip()
        if self.clear_check.isChecked():
            result["clear_api_key"] = True
        elif key:
            result["api_key"] = key
        return result


class SettingsPage(QWidget):
    providers_changed = Signal()

    def __init__(self, api: ApiClient, skills: SkillManager | None = None) -> None:
        super().__init__()
        self.api = api
        self.skills = skills or SkillManager()
        self.cards: list[ProviderCard] = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(40, 32, 40, 32)
        layout.setSpacing(12)
        title = QLabel("Settings")
        title.setObjectName("pageTitle")
        layout.addWidget(title)
        layout.addWidget(
            _muted(
                "Connect your AI providers. Keys stay on this machine and are never returned "
                "to the interface."
            )
        )
        tabs = QTabWidget()
        layout.addWidget(tabs, 1)

        # Providers tab.
        providers_tab = QWidget()
        providers_layout = QVBoxLayout(providers_tab)
        providers_layout.setContentsMargins(16, 14, 16, 14)
        providers_layout.setSpacing(10)
        preset_row = QHBoxLayout()
        preset_row.setSpacing(6)
        preset_row.addWidget(_section_title("ADD PROVIDER"))
        preset_row.addSpacing(8)
        for key, label in [
            ("nvidia", "NVIDIA API"),
            ("gemini", "Gemini API"),
            ("ollama", "Ollama"),
            ("lmstudio", "LM Studio"),
            ("custom", "Custom"),
        ]:
            button = QPushButton(label)
            button.setObjectName("chip")
            button.clicked.connect(lambda checked=False, k=key: self.add_preset(k))
            preset_row.addWidget(button)
        preset_row.addStretch(1)
        providers_layout.addLayout(preset_row)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        self.providers_container = QWidget()
        self.providers_layout = QVBoxLayout(self.providers_container)
        self.providers_layout.setContentsMargins(0, 0, 8, 0)
        self.providers_layout.setSpacing(10)
        self.providers_layout.addStretch(1)
        scroll.setWidget(self.providers_container)
        providers_layout.addWidget(scroll, 1)
        save_row = QHBoxLayout()
        save_button = QPushButton("Save providers")
        save_button.setObjectName("primary")
        save_button.clicked.connect(self.save_providers)
        save_row.addWidget(save_button)
        self.status_label = _muted("")
        save_row.addWidget(self.status_label, 1)
        providers_layout.addLayout(save_row)
        self.descriptors_label = _muted("")
        providers_layout.addWidget(self.descriptors_label)
        tabs.addTab(providers_tab, "AI Providers")

        # Event log tab.
        events_tab = QWidget()
        events_layout = QVBoxLayout(events_tab)
        events_layout.setContentsMargins(16, 14, 16, 14)
        events_layout.setSpacing(10)
        events_head = QHBoxLayout()
        events_head.addWidget(_section_title("RECENT ENGINE EVENTS"))
        events_head.addStretch(1)
        refresh = QPushButton("Refresh")
        refresh.setObjectName("chip")
        refresh.clicked.connect(self.refresh_events)
        events_head.addWidget(refresh)
        events_layout.addLayout(events_head)
        self.events_view = QPlainTextEdit()
        self.events_view.setReadOnly(True)
        mono = QFont("Cascadia Mono", 10)
        self.events_view.setFont(mono)
        events_layout.addWidget(self.events_view, 1)
        tabs.addTab(events_tab, "Event Log")

        # Skills & MCP tab.
        skills_tab = QWidget()
        skills_layout = QVBoxLayout(skills_tab)
        skills_layout.setContentsMargins(16, 14, 16, 14)
        skills_layout.setSpacing(9)
        skills_layout.addWidget(_section_title("BUILT-IN SKILLS & MCP SERVERS"))
        skills_layout.addWidget(
            _muted(
                "Skills let JARVIS list/focus windows, open allow-listed apps, type or press "
                "allowed keys, read/write the clipboard, open http(s) links, save memories and "
                "speak. Every single action asks for your explicit permission first.\n"
                "Add MCP servers over stdio (for example: python my_server.py or npx some-mcp)."
            )
        )
        mcp_row_one = QHBoxLayout()
        mcp_row_one.setSpacing(8)
        self.mcp_name = QLineEdit()
        self.mcp_name.setPlaceholderText("Server name")
        mcp_row_one.addWidget(self.mcp_name, 1)
        self.mcp_command = QLineEdit()
        self.mcp_command.setPlaceholderText("Command (e.g. python, npx, C:\\path\\server.exe)")
        mcp_row_one.addWidget(self.mcp_command, 2)
        skills_layout.addLayout(mcp_row_one)
        mcp_row_two = QHBoxLayout()
        mcp_row_two.setSpacing(8)
        self.mcp_args = QLineEdit()
        self.mcp_args.setPlaceholderText('Args JSON array (e.g. ["-m", "my_mcp_server"])')
        mcp_row_two.addWidget(self.mcp_args, 1)
        self.mcp_env = QLineEdit()
        self.mcp_env.setPlaceholderText("Env JSON object (optional, e.g. {\"KEY\": \"value\"})")
        mcp_row_two.addWidget(self.mcp_env, 1)
        skills_layout.addLayout(mcp_row_two)
        mcp_add_row = QHBoxLayout()
        add_server = QPushButton("Add MCP server")
        add_server.setObjectName("primary")
        add_server.clicked.connect(self.add_mcp_server)
        mcp_add_row.addWidget(add_server)
        self.mcp_status = _muted("")
        mcp_add_row.addWidget(self.mcp_status, 1)
        skills_layout.addLayout(mcp_add_row)
        mcp_scroll = QScrollArea()
        mcp_scroll.setWidgetResizable(True)
        mcp_scroll.setMaximumHeight(180)
        self.mcp_container = QWidget()
        self.mcp_layout = QVBoxLayout(self.mcp_container)
        self.mcp_layout.setContentsMargins(0, 0, 8, 0)
        self.mcp_layout.setSpacing(8)
        mcp_scroll.setWidget(self.mcp_container)
        skills_layout.addWidget(mcp_scroll)
        tools_head = QHBoxLayout()
        tools_head.addWidget(_section_title("AVAILABLE TOOLS"))
        tools_head.addStretch(1)
        refresh_tools = QPushButton("Refresh MCP tools")
        refresh_tools.setObjectName("chip")
        refresh_tools.clicked.connect(self.refresh_mcp)
        tools_head.addWidget(refresh_tools)
        skills_layout.addLayout(tools_head)
        self.mcp_tools_view = QPlainTextEdit()
        self.mcp_tools_view.setReadOnly(True)
        self.mcp_tools_view.setFont(QFont("Cascadia Mono", 9))
        skills_layout.addWidget(self.mcp_tools_view, 1)
        tabs.addTab(skills_tab, "Skills and MCP")

        # About tab.
        about_tab = QWidget()
        about_layout = QVBoxLayout(about_tab)
        about_layout.setContentsMargins(20, 20, 20, 20)
        about_layout.setSpacing(10)
        about_title = QLabel("JARVIS Desktop 1.0.0")
        about_title.setStyleSheet("font-size: 18px; font-weight: 800;")
        about_layout.addWidget(about_title)
        about_layout.addWidget(
            _muted(
                "Local-first Windows desktop assistant. The backend binds only to 127.0.0.1, "
                "conversations and memories stay in SQLite/JSON on this machine, and provider "
                "keys are stored locally in providers.json without ever being echoed back to the UI.\n\n"
                "NVIDIA API: https://integrate.api.nvidia.com/v1 (OpenAI-compatible)\n"
                "Google Gemini: native generateContent/streamGenerateContent adapter\n"
                "Local AI: Ollama (localhost:11434/v1), LM Studio (localhost:1234/v1), vLLM\n\n"
                "Streaming, cancellation, conversation history, long-term memory and event log "
                "are all active in this window - no browser required."
            )
        )
        about_layout.addStretch(1)
        tabs.addTab(about_tab, "About")

        self.refresh_settings()
        self.refresh_mcp_ui()

    def add_preset(self, key: str) -> None:
        preset = dict(PRESETS[key])
        existing = {
            str(card.value().get("name") or "").strip().lower()
            for card in self.cards
        }
        name = str(preset["name"])
        if name.lower() in existing:
            self.set_status(f"{name} is already in the list.")
            return
        self._add_card(preset)
        self.set_status(f"Added {preset.get('display_name') or name}. Enter your key and save.")

    def _add_card(self, data: dict[str, Any]) -> None:
        card = ProviderCard(data)
        card.remove_requested.connect(self._remove_card)
        self.cards.append(card)
        self.providers_layout.insertWidget(self.providers_layout.count() - 1, card)

    def _remove_card(self, card: ProviderCard) -> None:
        if card in self.cards:
            self.cards.remove(card)
        card.setParent(None)
        card.deleteLater()

    def _clear_cards(self) -> None:
        for card in self.cards:
            card.setParent(None)
            card.deleteLater()
        self.cards = []

    def refresh_settings(self) -> None:
        try:
            rows = self.api.provider_settings()
            descriptors = self.api.providers()
        except JarvisApiError as exc:
            self.set_status(str(exc), bad=True)
            return
        self._clear_cards()
        for row in rows:
            self._add_card(row)
        self._render_descriptors(descriptors)
        if not rows:
            self.set_status("No providers configured yet. Add NVIDIA, Gemini or a local provider.")
        else:
            self.set_status(f"{len(rows)} provider(s) configured.")

    def _render_descriptors(self, descriptors: list[dict[str, Any]]) -> None:
        if not descriptors:
            self.descriptors_label.setText("")
            return
        lines = []
        for descriptor in descriptors:
            endpoint = str(descriptor.get("endpoint_kind") or "custom")
            host = descriptor.get("endpoint_host")
            lines.append(
                f"{descriptor.get('display_name') or descriptor.get('provider_id')}  •  "
                f"{descriptor.get('provider_type')} v{descriptor.get('adapter_version')}  •  "
                f"{endpoint}{' @ ' + str(host) if host else ''}"
            )
        self.descriptors_label.setText("\n".join(lines))

    def set_status(self, text: str, bad: bool = False) -> None:
        self.status_label.setText(text)
        self.status_label.setStyleSheet(f"color: {'#FF5C7A' if bad else '#8AA0BF'};")

    def save_providers(self) -> None:
        providers = []
        for card in self.cards:
            value = card.value()
            if not value.get("name") and not value.get("base_url"):
                continue
            providers.append(value)
        try:
            rows = self.api.save_provider_settings(providers)
        except JarvisApiError as exc:
            self.set_status(str(exc), bad=True)
            return
        self._clear_cards()
        for row in rows:
            self._add_card(row)
        try:
            self._render_descriptors(self.api.providers())
        except JarvisApiError:
            pass
        self.set_status("Saved. Providers are ready.")
        self.providers_changed.emit()

    def set_mcp_status(self, text: str, bad: bool = False) -> None:
        self.mcp_status.setText(text)
        self.mcp_status.setStyleSheet(f"color: {'#FF5C7A' if bad else '#8AA0BF'};")

    def add_mcp_server(self) -> None:
        name = self.mcp_name.text().strip()
        command = self.mcp_command.text().strip()
        if not name or not command:
            self.set_mcp_status("Server name and command are required.", bad=True)
            return
        try:
            raw_args = self.mcp_args.text().strip()
            parsed_args = json.loads(raw_args) if raw_args else []
            if not isinstance(parsed_args, list) or not all(
                isinstance(item, str) for item in parsed_args
            ):
                raise ValueError("args must be a JSON array of strings")
            raw_env = self.mcp_env.text().strip()
            parsed_env = json.loads(raw_env) if raw_env else {}
            if not isinstance(parsed_env, dict) or not all(
                isinstance(k, str) and isinstance(v, str) for k, v in parsed_env.items()
            ):
                raise ValueError("env must be a JSON object of string values")
        except ValueError as exc:
            self.set_mcp_status(f"Invalid JSON: {exc}", bad=True)
            return
        servers = self.skills.servers()
        if any(str(item.get("name") or "").lower() == name.lower() for item in servers):
            self.set_mcp_status(f"A server named {name!r} already exists.", bad=True)
            return
        servers.append(
            {
                "name": name[:80],
                "command": command[:500],
                "args": parsed_args[:40],
                "env": parsed_env,
                "enabled": True,
            }
        )
        self.skills.set_servers(servers)
        self.mcp_name.clear()
        self.mcp_command.clear()
        self.mcp_args.clear()
        self.mcp_env.clear()
        self.refresh_mcp_ui()
        if any(server_name == name for server_name in self.skills.clients):
            self.set_mcp_status(f"Added {name}. MCP tools discovered.")
        elif self.skills.errors:
            self.set_mcp_status(f"Added {name}, but it failed: {self.skills.errors[-1]}", bad=True)
        else:
            self.set_mcp_status(f"Saved {name} (disabled).")

    def _render_mcp_servers(self) -> None:
        while self.mcp_layout.count():
            item = self.mcp_layout.takeAt(0)
            if item is None:
                continue
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        servers = self.skills.servers()
        if not servers:
            self.mcp_layout.addWidget(
                _muted("No MCP servers configured yet. Add one above, then refresh tools.")
            )
            self.mcp_layout.addStretch(1)
            return
        for server in servers:
            card = QFrame()
            card.setObjectName("card")
            row = QHBoxLayout(card)
            row.setContentsMargins(12, 9, 12, 9)
            row.setSpacing(9)
            enabled = QCheckBox()
            enabled.setChecked(bool(server.get("enabled", True)))
            enabled.setToolTip("Enable this MCP server")
            name = str(server["name"])
            enabled.toggled.connect(
                lambda checked, n=name: self._toggle_mcp_server(n, checked)
            )
            row.addWidget(enabled)
            args_text = " ".join(str(a) for a in server.get("args") or [])
            label = QLabel(f"{name}  -  {server['command']} {args_text}".strip())
            label.setWordWrap(True)
            row.addWidget(label, 1)
            remove = QPushButton("Remove")
            remove.setObjectName("ghost")
            remove.clicked.connect(lambda checked=False, n=name: self._remove_mcp_server(n))
            row.addWidget(remove)
            self.mcp_layout.addWidget(card)
        self.mcp_layout.addStretch(1)

    def _toggle_mcp_server(self, name: str, enabled: bool) -> None:
        servers = []
        for item in self.skills.servers():
            entry = dict(item)
            if entry.get("name") == name:
                entry["enabled"] = enabled
            servers.append(entry)
        self.skills.set_servers(servers)
        self.refresh_mcp_ui()

    def _remove_mcp_server(self, name: str) -> None:
        servers = [item for item in self.skills.servers() if item.get("name") != name]
        self.skills.set_servers(servers)
        self.refresh_mcp_ui()
        self.set_mcp_status(f"Removed {name}.")

    def refresh_mcp(self) -> None:
        self.skills.refresh_mcp()
        self.refresh_mcp_ui()
        if self.skills.errors:
            self.set_mcp_status("MCP refresh finished with errors.", bad=True)
        else:
            self.set_mcp_status("MCP tools refreshed.")

    def refresh_mcp_ui(self) -> None:
        self._render_mcp_servers()
        tools = self.skills.list_tools()
        lines: list[str] = []
        for tool in tools:
            description = str(tool.get("description") or "").replace("\n", " ")[:220]
            lines.append(f"{tool['name']}  [{tool['source']}]\n  {description}")
        if self.skills.errors:
            lines.append("")
            lines.append("MCP errors:")
            lines.extend(f"  - {error}" for error in self.skills.errors)
        self.mcp_tools_view.setPlainText("\n".join(lines) if lines else "No tools available.")
        mcp_count = sum(1 for tool in tools if str(tool["source"]).startswith("mcp:"))
        status = f"{len(tools)} tool(s) available ({mcp_count} from MCP)"
        if self.skills.errors:
            status += f" - {len(self.skills.errors)} error(s)"
        self.set_mcp_status(status, bad=bool(self.skills.errors))

    def refresh_events(self) -> None:
        try:
            events = self.api.events(limit=120)
        except JarvisApiError as exc:
            self.events_view.setPlainText(f"Could not load events: {exc}")
            return
        lines: list[str] = []
        for event in reversed(events):
            event_type = str(event.get("type") or "event")
            when = str(event.get("occurred_at") or "")
            data = event.get("data") or {}
            if isinstance(data, dict) and event_type == "run.delta":
                payload = {"delta": str(data.get("delta") or "")}
            else:
                payload = data
            lines.append(f"{when}  {event_type}")
            lines.append("  " + json.dumps(payload, ensure_ascii=False)[:600])
        self.events_view.setPlainText("\n".join(lines) if lines else "No events yet.")
