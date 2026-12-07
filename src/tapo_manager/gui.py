from __future__ import annotations

from datetime import datetime
from typing import Any, Callable, Optional

from PySide6.QtCore import Qt, QThreadPool
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from .models import DeviceSnapshot, DiscoveredCamera, SavedCamera
from .scanner import check_host_online, detect_default_subnet, scan_network
from .storage import CameraRepository
from .tapo_client import (
    _parse_enabled_flag,
    authenticate_camera,
    execute_camera_action,
    fetch_device_snapshot,
    format_day_night,
    format_device_time,
    format_firmware_update,
    format_sd_card,
)
from .workers import AsyncTaskWorker


class AuthDialog(QDialog):
    """Finestra di inserimento credenziali pytapo e verifica accesso."""

    def __init__(
        self,
        parent: Optional[QWidget],
        run_async: Callable[..., None],
        initial_ip: str = "",
        initial_port: int = 443,
        initial_model: str = "",
        initial_mac: str = "",
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Autenticazione Telecamera Tapo")
        self.setMinimumWidth(460)
        self._run_async = run_async
        self.verified_camera: Optional[SavedCamera] = None
        self.verified_password: str = ""
        self.verified_cloud_password: str = ""
        self._initial_mac = initial_mac

        layout = QVBoxLayout(self)

        hint = QLabel(
            "Inserisci l'account della telecamera configurato nell'app Tapo "
            "(Impostazioni -> Impostazioni avanzate -> Account telecamera) oppure "
            "'admin' con la password del cloud TP-Link per i firmware più recenti."
        )
        hint.setWordWrap(True)
        hint.setStyleSheet("color: #555; font-size: 12px;")
        layout.addWidget(hint)

        form = QFormLayout()
        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText(initial_model or "Es. Telecamera Ingresso")

        self.host_edit = QLineEdit(initial_ip)
        self.host_edit.setPlaceholderText("Es. 192.168.1.52")

        self.port_spin = QSpinBox()
        self.port_spin.setRange(1, 65535)
        self.port_spin.setValue(initial_port or 443)

        self.user_edit = QLineEdit("admin")
        self.user_edit.setPlaceholderText("admin oppure utente Camera Account")

        self.password_edit = QLineEdit()
        self.password_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.password_edit.setPlaceholderText("Password Camera Account o Cloud")

        self.cloud_password_edit = QLineEdit()
        self.cloud_password_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.cloud_password_edit.setPlaceholderText(
            "Opzionale (richiesta da firmware recenti SPAKE2+ / registrazioni SD)"
        )

        form.addRow("Nome in Dashboard:", self.name_edit)
        form.addRow("Indirizzo IP:", self.host_edit)
        form.addRow("Porta controllo:", self.port_spin)
        form.addRow("Username:", self.user_edit)
        form.addRow("Password:", self.password_edit)
        form.addRow("Cloud Password:", self.cloud_password_edit)
        layout.addLayout(form)

        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.hide()
        layout.addWidget(self.progress)

        self.status_label = QLabel("")
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)

        self.buttons = QDialogButtonBox()
        self.verify_btn = self.buttons.addButton(
            "Verifica e Aggiungi alla Dashboard", QDialogButtonBox.ButtonRole.AcceptRole
        )
        self.cancel_btn = self.buttons.addButton(QDialogButtonBox.StandardButton.Cancel)
        self.verify_btn.clicked.connect(self._on_verify_clicked)
        self.cancel_btn.clicked.connect(self.reject)
        layout.addWidget(self.buttons)

    def _on_verify_clicked(self) -> None:
        host = self.host_edit.text().strip()
        user = self.user_edit.text().strip()
        password = self.password_edit.text()
        cloud_password = self.cloud_password_edit.text()
        port = self.port_spin.value()

        if not host or not user or not password:
            self.status_label.setStyleSheet("color: #b00020;")
            self.status_label.setText("Compila almeno IP, Username e Password.")
            return

        self.verify_btn.setEnabled(False)
        self.progress.show()
        self.status_label.setStyleSheet("color: #333;")
        self.status_label.setText("Autenticazione pytapo in corso...")

        def on_success(res: dict[str, Any]) -> None:
            parsed = res["parsed"]
            dev_id = parsed.get("dev_id") or f"{host}:{port}"
            alias = (
                self.name_edit.text().strip()
                or parsed.get("alias")
                or parsed.get("model")
                or host
            )
            self.verified_camera = SavedCamera(
                camera_id=dev_id,
                name=alias,
                host=host,
                control_port=port,
                user=user,
                model=parsed.get("model") or "Tapo Camera",
                device_type=parsed.get("device_type") or "",
                mac=parsed.get("mac") or self._initial_mac,
                sw_version=parsed.get("sw_version") or "",
                hw_version=parsed.get("hw_version") or "",
            )
            self.verified_password = password
            self.verified_cloud_password = cloud_password
            self.progress.hide()
            self.accept()

        def on_error(err: str) -> None:
            self.progress.hide()
            self.verify_btn.setEnabled(True)
            self.status_label.setStyleSheet("color: #b00020;")
            self.status_label.setText(
                f"Autenticazione fallita (non aggiunta alla dashboard):\n{err}"
            )

        self._run_async(
            authenticate_camera,
            on_result=on_success,
            on_error=on_error,
            host=host,
            user=user,
            password=password,
            cloud_password=cloud_password,
            control_port=port,
        )


class MainWindow(QMainWindow):
    """Finestra principale dell'applicativo Tapo Manager."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Tapo Camera Manager (pytapo)")
        self.resize(1120, 760)

        self.thread_pool = QThreadPool.globalInstance()
        self._active_workers: set[AsyncTaskWorker] = set()

        self.repo = CameraRepository()
        self.discovered: list[DiscoveredCamera] = []
        self.saved_cameras: list[SavedCamera] = self.repo.load_cameras()
        self.camera_online_map: dict[str, bool] = {}
        self.selected_camera: Optional[SavedCamera] = None
        self.current_snapshot: Optional[DeviceSnapshot] = None

        self._build_ui()
        self._reload_saved_table()
        self.append_log(
            f"Applicativo avviato. {len(self.saved_cameras)} telecamere salvate caricate."
        )
        if self.saved_cameras:
            self._check_all_saved_online()

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        root_layout = QVBoxLayout(central)

        top_bar = QHBoxLayout()
        self.busy_label = QLabel("Pronto")
        self.busy_progress = QProgressBar()
        self.busy_progress.setRange(0, 0)
        self.busy_progress.setMaximumWidth(220)
        self.busy_progress.hide()
        top_bar.addWidget(self.busy_label)
        top_bar.addStretch()
        top_bar.addWidget(self.busy_progress)
        root_layout.addLayout(top_bar)

        splitter = QSplitter(Qt.Orientation.Vertical)
        root_layout.addWidget(splitter, stretch=1)

        self.tabs = QTabWidget()
        splitter.addWidget(self.tabs)

        self._build_discovery_tab()
        self._build_dashboard_tab()

        log_group = QGroupBox("Log e Diagnostica")
        log_layout = QVBoxLayout(log_group)
        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setMaximumBlockCount(1000)
        self.log_view.setStyleSheet("font-family: monospace; font-size: 12px;")

        log_btn_row = QHBoxLayout()
        clear_log_btn = QPushButton("Pulisci log")
        clear_log_btn.clicked.connect(self.log_view.clear)
        log_btn_row.addStretch()
        log_btn_row.addWidget(clear_log_btn)

        log_layout.addWidget(self.log_view)
        log_layout.addLayout(log_btn_row)
        splitter.addWidget(log_group)
        splitter.setSizes([540, 180])

    def _build_discovery_tab(self) -> None:
        tab = QWidget()
        layout = QVBoxLayout(tab)

        controls = QHBoxLayout()
        controls.addWidget(QLabel("Subnet / Range IP:"))
        self.subnet_edit = QLineEdit(detect_default_subnet())
        self.subnet_edit.setPlaceholderText("Es. 192.168.1.0/24 oppure 192.168.1.10-80")
        controls.addWidget(self.subnet_edit, stretch=1)

        self.scan_btn = QPushButton("Scansiona LAN")
        self.scan_btn.clicked.connect(self._on_scan_clicked)
        controls.addWidget(self.scan_btn)

        self.manual_auth_btn = QPushButton("Aggiungi IP manualmente...")
        self.manual_auth_btn.clicked.connect(self._on_manual_auth_clicked)
        controls.addWidget(self.manual_auth_btn)
        layout.addLayout(controls)

        self.discovery_table = QTableWidget(0, 6)
        self.discovery_table.setHorizontalHeaderLabels(
            ["IP", "Stato", "MAC Address", "Vendor / Rilevamento", "Porte", "Note"]
        )
        self.discovery_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.discovery_table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.discovery_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.discovery_table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.Stretch
        )
        self.discovery_table.itemSelectionChanged.connect(self._on_discovery_selected)
        layout.addWidget(self.discovery_table)

        bottom = QHBoxLayout()
        self.auth_selected_btn = QPushButton("Autentica e Aggiungi alla Dashboard")
        self.auth_selected_btn.setEnabled(False)
        self.auth_selected_btn.clicked.connect(self._on_auth_selected_clicked)
        bottom.addStretch()
        bottom.addWidget(self.auth_selected_btn)
        layout.addLayout(bottom)

        self.tabs.addTab(tab, "1. Rilevamento LAN")

    def _build_dashboard_tab(self) -> None:
        tab = QWidget()
        main_split = QSplitter(Qt.Orientation.Horizontal)
        outer = QVBoxLayout(tab)
        outer.addWidget(main_split)

        left_panel = QWidget()
        left_layout = QVBoxLayout(left_panel)

        left_btns = QHBoxLayout()
        self.check_online_btn = QPushButton("Verifica Online/Offline")
        self.check_online_btn.clicked.connect(self._check_all_saved_online)
        self.remove_cam_btn = QPushButton("Rimuovi selezionata")
        self.remove_cam_btn.setEnabled(False)
        self.remove_cam_btn.clicked.connect(self._on_remove_camera_clicked)
        left_btns.addWidget(self.check_online_btn)
        left_btns.addWidget(self.remove_cam_btn)
        left_layout.addLayout(left_btns)

        self.saved_table = QTableWidget(0, 4)
        self.saved_table.setHorizontalHeaderLabels(["Nome", "IP", "Modello", "Stato"])
        self.saved_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.saved_table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.saved_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.saved_table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.Stretch
        )
        self.saved_table.itemSelectionChanged.connect(self._on_saved_camera_selected)
        left_layout.addWidget(self.saved_table)
        main_split.addWidget(left_panel)

        # Pannello destro dentro QScrollArea per impedire espansioni orizzontali forzate
        right_scroll = QScrollArea()
        right_scroll.setWidgetResizable(True)
        right_scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        right_panel = QWidget()
        right_scroll.setWidget(right_panel)
        right_layout = QVBoxLayout(right_panel)

        header_row = QHBoxLayout()
        self.cam_title_label = QLabel("Seleziona una telecamera dalla lista")
        self.cam_title_label.setStyleSheet("font-size: 15px; font-weight: bold;")
        self.cam_title_label.setWordWrap(True)
        self.cam_title_label.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        self.refresh_cam_btn = QPushButton("Connetti / Aggiorna stato")
        self.refresh_cam_btn.setEnabled(False)
        self.refresh_cam_btn.clicked.connect(self._refresh_selected_camera)
        header_row.addWidget(self.cam_title_label, stretch=1)
        header_row.addWidget(self.refresh_cam_btn)
        right_layout.addLayout(header_row)

        info_group = QGroupBox("Informazioni Dispositivo")
        info_grid = QGridLayout(info_group)
        self.info_model = QLabel("-")
        self.info_fw = QLabel("-")
        self.info_mac = QLabel("-")
        self.info_sd = QLabel("-")
        self.info_time = QLabel("-")
        self.info_ota = QLabel("-")

        for lbl in (
            self.info_model,
            self.info_fw,
            self.info_mac,
            self.info_sd,
            self.info_time,
            self.info_ota,
        ):
            lbl.setWordWrap(True)
            lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)

        info_grid.addWidget(QLabel("Modello / Tipo:"), 0, 0, Qt.AlignmentFlag.AlignTop)
        info_grid.addWidget(self.info_model, 0, 1)
        info_grid.addWidget(QLabel("Firmware / HW:"), 0, 2, Qt.AlignmentFlag.AlignTop)
        info_grid.addWidget(self.info_fw, 0, 3)
        info_grid.addWidget(QLabel("MAC:"), 1, 0, Qt.AlignmentFlag.AlignTop)
        info_grid.addWidget(self.info_mac, 1, 1)
        info_grid.addWidget(QLabel("Scheda SD:"), 1, 2, Qt.AlignmentFlag.AlignTop)
        info_grid.addWidget(self.info_sd, 1, 3)
        info_grid.addWidget(QLabel("Ora camera:"), 2, 0, Qt.AlignmentFlag.AlignTop)
        info_grid.addWidget(self.info_time, 2, 1)
        info_grid.addWidget(QLabel("Update FW:"), 2, 2, Qt.AlignmentFlag.AlignTop)
        info_grid.addWidget(self.info_ota, 2, 3)
        info_grid.setColumnStretch(1, 1)
        info_grid.setColumnStretch(3, 1)
        right_layout.addWidget(info_group)

        ctrl_group = QGroupBox("Controlli Telecamera (pytapo)")
        ctrl_grid = QGridLayout(ctrl_group)

        self.led_status = QLabel("-")
        self.led_on_btn = QPushButton("LED ON")
        self.led_off_btn = QPushButton("LED OFF")
        self.led_on_btn.clicked.connect(lambda: self._run_cam_action("set_led", True, "LED ON"))
        self.led_off_btn.clicked.connect(lambda: self._run_cam_action("set_led", False, "LED OFF"))
        ctrl_grid.addWidget(QLabel("LED di stato:"), 0, 0)
        ctrl_grid.addWidget(self.led_status, 0, 1)
        ctrl_grid.addWidget(self.led_on_btn, 0, 2)
        ctrl_grid.addWidget(self.led_off_btn, 0, 3)

        self.privacy_status = QLabel("-")
        self.privacy_on_btn = QPushButton("Attiva Privacy")
        self.privacy_off_btn = QPushButton("Disattiva Privacy")
        self.privacy_on_btn.clicked.connect(
            lambda: self._run_cam_action("set_privacy", True, "Privacy ON")
        )
        self.privacy_off_btn.clicked.connect(
            lambda: self._run_cam_action("set_privacy", False, "Privacy OFF")
        )
        ctrl_grid.addWidget(QLabel("Privacy Mode:"), 1, 0)
        ctrl_grid.addWidget(self.privacy_status, 1, 1)
        ctrl_grid.addWidget(self.privacy_on_btn, 1, 2)
        ctrl_grid.addWidget(self.privacy_off_btn, 1, 3)

        self.motion_status = QLabel("-")
        self.motion_on_btn = QPushButton("Motion ON")
        self.motion_off_btn = QPushButton("Motion OFF")
        self.motion_on_btn.clicked.connect(
            lambda: self._run_cam_action("set_motion", True, "Motion Detection ON")
        )
        self.motion_off_btn.clicked.connect(
            lambda: self._run_cam_action("set_motion", False, "Motion Detection OFF")
        )
        ctrl_grid.addWidget(QLabel("Rilevamento Movimento:"), 2, 0)
        ctrl_grid.addWidget(self.motion_status, 2, 1)
        ctrl_grid.addWidget(self.motion_on_btn, 2, 2)
        ctrl_grid.addWidget(self.motion_off_btn, 2, 3)

        self.alarm_status = QLabel("-")
        self.alarm_on_btn = QPushButton("Allarme ON")
        self.alarm_off_btn = QPushButton("Allarme OFF")
        self.alarm_on_btn.clicked.connect(
            lambda: self._run_cam_action("set_alarm", True, "Allarme ON")
        )
        self.alarm_off_btn.clicked.connect(
            lambda: self._run_cam_action("set_alarm", False, "Allarme OFF")
        )
        ctrl_grid.addWidget(QLabel("Allarme / Sirena:"), 3, 0)
        ctrl_grid.addWidget(self.alarm_status, 3, 1)
        ctrl_grid.addWidget(self.alarm_on_btn, 3, 2)
        ctrl_grid.addWidget(self.alarm_off_btn, 3, 3)

        self.dn_status = QLabel("-")
        self.dn_combo = QComboBox()
        self.dn_combo.addItems(["auto", "on", "off"])
        self.dn_apply_btn = QPushButton("Applica IR")
        self.dn_apply_btn.clicked.connect(
            lambda: self._run_cam_action(
                "set_day_night",
                self.dn_combo.currentText(),
                f"Modalità Giorno/Notte -> {self.dn_combo.currentText()}",
            )
        )
        ctrl_grid.addWidget(QLabel("Visione Notturna (IR):"), 4, 0)
        ctrl_grid.addWidget(self.dn_status, 4, 1)
        ctrl_grid.addWidget(self.dn_combo, 4, 2)
        ctrl_grid.addWidget(self.dn_apply_btn, 4, 3)

        right_layout.addWidget(ctrl_group)

        ptz_group = QGroupBox("Movimento Motorizzato (PTZ) e Preset")
        ptz_layout = QHBoxLayout(ptz_group)

        pad_grid = QGridLayout()
        self.ptz_step_spin = QSpinBox()
        self.ptz_step_spin.setRange(5, 90)
        self.ptz_step_spin.setValue(15)
        self.ptz_up_btn = QPushButton("Su")
        self.ptz_down_btn = QPushButton("Giù")
        self.ptz_left_btn = QPushButton("Sinistra")
        self.ptz_right_btn = QPushButton("Destra")
        self.ptz_cal_btn = QPushButton("Calibra Motore")

        self.ptz_up_btn.clicked.connect(
            lambda: self._run_cam_action(
                "move_motor", (0, self.ptz_step_spin.value()), "PTZ Su", refresh=False
            )
        )
        self.ptz_down_btn.clicked.connect(
            lambda: self._run_cam_action(
                "move_motor", (0, -self.ptz_step_spin.value()), "PTZ Giù", refresh=False
            )
        )
        self.ptz_left_btn.clicked.connect(
            lambda: self._run_cam_action(
                "move_motor", (-self.ptz_step_spin.value(), 0), "PTZ Sinistra", refresh=False
            )
        )
        self.ptz_right_btn.clicked.connect(
            lambda: self._run_cam_action(
                "move_motor", (self.ptz_step_spin.value(), 0), "PTZ Destra", refresh=False
            )
        )
        self.ptz_cal_btn.clicked.connect(
            lambda: self._run_cam_action(
                "calibrate_motor", None, "Calibrazione motore", refresh=False
            )
        )

        pad_grid.addWidget(QLabel("Step:"), 0, 0)
        pad_grid.addWidget(self.ptz_step_spin, 0, 2)
        pad_grid.addWidget(self.ptz_up_btn, 0, 1)
        pad_grid.addWidget(self.ptz_left_btn, 1, 0)
        pad_grid.addWidget(self.ptz_cal_btn, 1, 1)
        pad_grid.addWidget(self.ptz_right_btn, 1, 2)
        pad_grid.addWidget(self.ptz_down_btn, 2, 1)
        ptz_layout.addLayout(pad_grid)

        preset_col = QVBoxLayout()
        preset_col.addWidget(QLabel("Preset salvati:"))
        self.preset_combo = QComboBox()
        self.goto_preset_btn = QPushButton("Vai al Preset")
        self.goto_preset_btn.clicked.connect(self._on_goto_preset)
        preset_col.addWidget(self.preset_combo)
        preset_col.addWidget(self.goto_preset_btn)
        preset_col.addStretch()
        ptz_layout.addLayout(preset_col)

        right_layout.addWidget(ptz_group)

        danger_row = QHBoxLayout()
        danger_row.addStretch()
        self.reboot_btn = QPushButton("Riavvia Telecamera")
        self.reboot_btn.setStyleSheet(
            "background-color: #b00020; color: white; font-weight: bold; padding: 8px 16px;"
        )
        self.reboot_btn.clicked.connect(self._on_reboot_clicked)
        danger_row.addWidget(self.reboot_btn)
        right_layout.addLayout(danger_row)

        right_layout.addStretch()
        main_split.addWidget(right_scroll)
        main_split.setSizes([380, 720])

        self._set_controls_enabled(False)
        self.tabs.addTab(tab, "2. Dashboard Telecamere")

    def append_log(self, msg: str) -> None:
        ts = datetime.now().strftime("%H:%M:%S")
        self.log_view.appendPlainText(f"[{ts}] {msg}")

    def _set_busy(self, busy: bool, text: str = "Pronto") -> None:
        self.busy_label.setText(text)
        self.busy_progress.setVisible(busy)

    def _run_async(
        self,
        fn: Callable[..., Any],
        on_result: Optional[Callable[[Any], None]] = None,
        on_error: Optional[Callable[[str], None]] = None,
        busy_text: Optional[str] = None,
        *args: Any,
        **kwargs: Any,
    ) -> None:
        if busy_text:
            self._set_busy(True, busy_text)

        worker = AsyncTaskWorker(fn, *args, **kwargs)
        self._active_workers.add(worker)

        if on_result:
            worker.signals.result.connect(on_result)
        if on_error:
            worker.signals.error.connect(on_error)
        worker.signals.log.connect(self.append_log)

        def cleanup() -> None:
            self._active_workers.discard(worker)
            if not self._active_workers:
                self._set_busy(False, "Pronto")

        worker.signals.finished.connect(cleanup)
        self.thread_pool.start(worker)

    def _set_controls_enabled(self, enabled: bool) -> None:
        for w in (
            self.led_on_btn,
            self.led_off_btn,
            self.privacy_on_btn,
            self.privacy_off_btn,
            self.motion_on_btn,
            self.motion_off_btn,
            self.alarm_on_btn,
            self.alarm_off_btn,
            self.dn_combo,
            self.dn_apply_btn,
            self.ptz_step_spin,
            self.ptz_up_btn,
            self.ptz_down_btn,
            self.ptz_left_btn,
            self.ptz_right_btn,
            self.ptz_cal_btn,
            self.preset_combo,
            self.goto_preset_btn,
            self.reboot_btn,
        ):
            w.setEnabled(enabled)

    def _on_scan_clicked(self) -> None:
        target = self.subnet_edit.text().strip()
        self.scan_btn.setEnabled(False)
        self.auth_selected_btn.setEnabled(False)
        self.discovery_table.setRowCount(0)
        self.append_log(f"Avvio rilevamento LAN su '{target}'...")

        def on_done(results: list[DiscoveredCamera]) -> None:
            self.scan_btn.setEnabled(True)
            self.discovered = results
            self._populate_discovery_table()
            self.append_log(f"Rilevamento completato: {len(results)} host trovati.")

        def on_err(err: str) -> None:
            self.scan_btn.setEnabled(True)
            QMessageBox.warning(self, "Errore scansione", err)

        self._run_async(
            scan_network,
            on_result=on_done,
            on_error=on_err,
            busy_text=f"Scansione {target}...",
            target=target,
        )

    def _populate_discovery_table(self) -> None:
        self.discovery_table.setRowCount(len(self.discovered))
        for row, cam in enumerate(self.discovered):
            ip_item = QTableWidgetItem(cam.ip)
            status_item = QTableWidgetItem("Online" if cam.online else "Offline")
            status_item.setForeground(QColor("#1b7f37" if cam.online else "#b00020"))
            mac_item = QTableWidgetItem(cam.mac or "N/D")
            vendor_text = cam.vendor or ("Probabile Tapo" if cam.is_likely_tapo else "Altro")
            vendor_item = QTableWidgetItem(vendor_text)
            if cam.is_likely_tapo:
                vendor_item.setForeground(QColor("#0b57d0"))
            ports_item = QTableWidgetItem(", ".join(str(p) for p in cam.open_ports) or "-")
            note_item = QTableWidgetItem(cam.discovery_note)

            for col, item in enumerate(
                (ip_item, status_item, mac_item, vendor_item, ports_item, note_item)
            ):
                self.discovery_table.setItem(row, col, item)

    def _on_discovery_selected(self) -> None:
        rows = self.discovery_table.selectionModel().selectedRows()
        self.auth_selected_btn.setEnabled(bool(rows))

    def _on_auth_selected_clicked(self) -> None:
        rows = self.discovery_table.selectionModel().selectedRows()
        if not rows:
            return
        cam = self.discovered[rows[0].row()]
        self._open_auth_dialog(
            initial_ip=cam.ip,
            initial_port=cam.port or 443,
            initial_model=cam.model_hint,
            initial_mac=cam.mac,
        )

    def _on_manual_auth_clicked(self) -> None:
        self._open_auth_dialog()

    def _open_auth_dialog(
        self,
        initial_ip: str = "",
        initial_port: int = 443,
        initial_model: str = "",
        initial_mac: str = "",
    ) -> None:
        dlg = AuthDialog(
            self,
            run_async=self._run_async,
            initial_ip=initial_ip,
            initial_port=initial_port,
            initial_model=initial_model,
            initial_mac=initial_mac,
        )
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.verified_camera is not None:
            saved = self.repo.upsert_camera(
                dlg.verified_camera,
                password=dlg.verified_password,
                cloud_password=dlg.verified_cloud_password,
            )
            self.saved_cameras = self.repo.load_cameras()
            self.camera_online_map[saved.camera_id] = True
            self._reload_saved_table()
            self.append_log(
                f"Telecamera '{saved.name}' ({saved.host}) autenticata e salvata "
                f"[backend segreti: {saved.secret_backend}]."
            )
            self.tabs.setCurrentIndex(1)

    def _reload_saved_table(self) -> None:
        selected_id = self.selected_camera.camera_id if self.selected_camera else None
        self.saved_table.blockSignals(True)
        try:
            self.saved_table.setRowCount(len(self.saved_cameras))
            for row, cam in enumerate(self.saved_cameras):
                online = self.camera_online_map.get(cam.camera_id)
                status_text = (
                    "Verifica..." if online is None else ("Online" if online else "Offline")
                )
                status_item = QTableWidgetItem(status_text)
                if online is True:
                    status_item.setForeground(QColor("#1b7f37"))
                elif online is False:
                    status_item.setForeground(QColor("#b00020"))

                self.saved_table.setItem(row, 0, QTableWidgetItem(cam.name))
                self.saved_table.setItem(
                    row, 1, QTableWidgetItem(f"{cam.host}:{cam.control_port}")
                )
                self.saved_table.setItem(row, 2, QTableWidgetItem(cam.model))
                self.saved_table.setItem(row, 3, status_item)
                if selected_id and cam.camera_id == selected_id:
                    self.saved_table.selectRow(row)
        finally:
            self.saved_table.blockSignals(False)

    def _check_all_saved_online(self) -> None:
        if not self.saved_cameras:
            return

        def check_all() -> dict[str, bool]:
            return {
                cam.camera_id: check_host_online(cam.host, cam.control_port)
                for cam in self.saved_cameras
            }

        def on_done(res: dict[str, bool]) -> None:
            self.camera_online_map.update(res)
            self._reload_saved_table()
            online_cnt = sum(1 for v in res.values() if v)
            self.append_log(
                f"Controllo stato dashboard: {online_cnt}/{len(res)} telecamere online."
            )

        self._run_async(
            check_all,
            on_result=on_done,
            busy_text="Verifica stato telecamere...",
        )

    def _on_saved_camera_selected(self) -> None:
        rows = self.saved_table.selectionModel().selectedRows()
        if not rows:
            self.selected_camera = None
            self.refresh_cam_btn.setEnabled(False)
            self.remove_cam_btn.setEnabled(False)
            self._set_controls_enabled(False)
            return

        cam = self.saved_cameras[rows[0].row()]
        self.selected_camera = cam
        self.refresh_cam_btn.setEnabled(True)
        self.remove_cam_btn.setEnabled(True)
        self.cam_title_label.setText(f"{cam.name} ({cam.host})")
        self._refresh_selected_camera()

    def _on_remove_camera_clicked(self) -> None:
        if not self.selected_camera:
            return
        cam = self.selected_camera
        reply = QMessageBox.question(
            self,
            "Rimuovi telecamera",
            f"Rimuovere '{cam.name}' ({cam.host}) dalla Dashboard e cancellare le credenziali salvate?",
        )
        if reply == QMessageBox.StandardButton.Yes:
            self.repo.remove_camera(cam.camera_id)
            self.saved_cameras = self.repo.load_cameras()
            self.selected_camera = None
            self._reload_saved_table()
            self._set_controls_enabled(False)
            self.cam_title_label.setText("Seleziona una telecamera dalla lista")
            self.append_log(f"Telecamera '{cam.name}' rimossa.")

    def _get_selected_credentials(self) -> Optional[tuple[str, str]]:
        if not self.selected_camera:
            return None
        creds = self.repo.vault.load_credentials(
            self.selected_camera.camera_id,
            preferred_backend=self.selected_camera.secret_backend,
        )
        if creds is None:
            QMessageBox.critical(
                self,
                "Credenziali mancanti",
                "Impossibile recuperare le password dal vault sicuro. "
                "Rimuovi e riautentica la telecamera.",
            )
        return creds

    def _refresh_selected_camera(self) -> None:
        if not self.selected_camera:
            return
        cam = self.selected_camera
        creds = self._get_selected_credentials()
        if creds is None:
            return
        password, cloud_password = creds

        self._set_controls_enabled(False)
        self.append_log(f"Connessione a {cam.name} ({cam.host})...")

        def on_snapshot(snap: DeviceSnapshot) -> None:
            self.current_snapshot = snap
            self.camera_online_map[cam.camera_id] = True
            self._reload_saved_table()
            self._apply_snapshot_to_ui(snap)
            self.append_log(f"Stato aggiornato per {cam.name}.")

        def on_err(err: str) -> None:
            self.camera_online_map[cam.camera_id] = False
            self._reload_saved_table()
            self._set_controls_enabled(False)
            self.append_log(f"Connessione fallita per {cam.name}: {err}")
            QMessageBox.warning(
                self, "Telecamera non raggiungibile / Errore pytapo", err
            )

        self._run_async(
            fetch_device_snapshot,
            on_result=on_snapshot,
            on_error=on_err,
            busy_text=f"Interrogazione {cam.name}...",
            host=cam.host,
            user=cam.user,
            password=password,
            cloud_password=cloud_password,
            control_port=cam.control_port,
        )

    def _apply_snapshot_to_ui(self, snap: DeviceSnapshot) -> None:
        self._set_controls_enabled(True)
        b = snap.basic_info
        self.info_model.setText(f"{b.get('model', '-')} ({b.get('device_type', '-')})")
        self.info_fw.setText(f"{b.get('sw_version', '-')} / HW {b.get('hw_version', '-')}")
        self.info_mac.setText(b.get("mac") or "-")

        if snap.sd_card.supported:
            self.info_sd.setText(format_sd_card(snap.sd_card.value))
            self.info_sd.setToolTip(str(snap.sd_card.value))
        else:
            self.info_sd.setText("Non supportata / Assente")
            self.info_sd.setToolTip(snap.sd_card.error)

        if snap.device_time.supported:
            self.info_time.setText(format_device_time(snap.device_time.value))
            self.info_time.setToolTip(str(snap.device_time.value))
        else:
            self.info_time.setText("N/D")
            self.info_time.setToolTip(snap.device_time.error)

        if snap.firmware_update.supported:
            self.info_ota.setText(format_firmware_update(snap.firmware_update.value))
            self.info_ota.setToolTip(str(snap.firmware_update.value))
        else:
            self.info_ota.setText("N/D")
            self.info_ota.setToolTip(snap.firmware_update.error)

        if snap.led.supported:
            led_on = _parse_enabled_flag(snap.led.value)
            self.led_status.setText("Acceso" if led_on else "Spento")
            self.led_on_btn.setEnabled(True)
            self.led_off_btn.setEnabled(True)
        else:
            self.led_status.setText("Non supportato")
            self.led_on_btn.setEnabled(False)
            self.led_off_btn.setEnabled(False)

        if snap.privacy.supported:
            priv_on = _parse_enabled_flag(snap.privacy.value)
            self.privacy_status.setText("Attiva" if priv_on else "Disattiva")
            self.privacy_on_btn.setEnabled(True)
            self.privacy_off_btn.setEnabled(True)
        else:
            self.privacy_status.setText("Non supportata")
            self.privacy_on_btn.setEnabled(False)
            self.privacy_off_btn.setEnabled(False)

        if snap.motion.supported:
            mot_on = _parse_enabled_flag(snap.motion.value)
            self.motion_status.setText("Attivo" if mot_on else "Disattivo")
            self.motion_on_btn.setEnabled(True)
            self.motion_off_btn.setEnabled(True)
        else:
            self.motion_status.setText("Non supportato")
            self.motion_on_btn.setEnabled(False)
            self.motion_off_btn.setEnabled(False)

        if snap.alarm.supported:
            al_on = _parse_enabled_flag(snap.alarm.value)
            self.alarm_status.setText("Attivo" if al_on else "Disattivo")
            self.alarm_on_btn.setEnabled(True)
            self.alarm_off_btn.setEnabled(True)
        else:
            self.alarm_status.setText("Non supportato")
            self.alarm_on_btn.setEnabled(False)
            self.alarm_off_btn.setEnabled(False)

        if snap.day_night.supported:
            dn_str = format_day_night(snap.day_night.value)
            self.dn_status.setText(dn_str)
            idx = self.dn_combo.findText(dn_str.lower())
            if idx >= 0:
                self.dn_combo.setCurrentIndex(idx)
            self.dn_combo.setEnabled(True)
            self.dn_apply_btn.setEnabled(True)
        else:
            self.dn_status.setText("Non supportata")
            self.dn_combo.setEnabled(False)
            self.dn_apply_btn.setEnabled(False)

        self.preset_combo.clear()
        if snap.presets.supported and isinstance(snap.presets.value, dict):
            for pid, pname in snap.presets.value.items():
                self.preset_combo.addItem(f"{pname} (ID: {pid})", userData=pid)
            has_presets = self.preset_combo.count() > 0
            self.preset_combo.setEnabled(has_presets)
            self.goto_preset_btn.setEnabled(has_presets)
        else:
            self.preset_combo.addItem("Nessun preset / PTZ non supportato")
            self.preset_combo.setEnabled(False)
            self.goto_preset_btn.setEnabled(False)

    def _run_cam_action(
        self, action: str, param: Any, label: str, refresh: bool = True
    ) -> None:
        if not self.selected_camera:
            return
        cam = self.selected_camera
        creds = self._get_selected_credentials()
        if creds is None:
            return
        password, cloud_password = creds

        self.append_log(f"Esecuzione '{label}' su {cam.name}...")

        def on_ok(_res: Any) -> None:
            self.append_log(f"Operazione '{label}' completata su {cam.name}.")
            if refresh:
                self._refresh_selected_camera()

        def on_err(err: str) -> None:
            self.append_log(f"Operazione '{label}' non riuscita su {cam.name}: {err}")
            QMessageBox.warning(
                self,
                "Operazione non supportata o fallita",
                f"Impossibile eseguire '{label}' su questo modello/firmware:\n{err}",
            )

        self._run_async(
            execute_camera_action,
            on_result=on_ok,
            on_error=on_err,
            busy_text=f"{label}...",
            host=cam.host,
            user=cam.user,
            password=password,
            cloud_password=cloud_password,
            control_port=cam.control_port,
            action=action,
            param=param,
        )

    def _on_goto_preset(self) -> None:
        pid = self.preset_combo.currentData()
        if pid is None:
            return
        self._run_cam_action("goto_preset", pid, f"Vai al Preset {pid}", refresh=False)

    def _on_reboot_clicked(self) -> None:
        if not self.selected_camera:
            return
        cam = self.selected_camera
        reply = QMessageBox.warning(
            self,
            "Conferma Riavvio Telecamera",
            f"Sei sicuro di voler riavviare la telecamera '{cam.name}' ({cam.host})?\n\n"
            "La registrazione e lo streaming si interromperanno temporaneamente per circa 30-60 secondi.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            self.append_log(f"Riavvio annullato dall'utente per {cam.name}.")
            return

        self._run_cam_action("reboot", None, "Riavvio telecamera", refresh=False)