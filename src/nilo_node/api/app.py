"""FastAPI application and modular routers."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from nilo_node import __version__
from nilo_node.api.routers.audio import create_audio_router
from nilo_node.api.routers.bluetooth import create_bluetooth_router
from nilo_node.api.routers.camera import create_camera_router
from nilo_node.api.routers.cardmed import create_cardmed_router
from nilo_node.api.routers.chunks import create_chunks_router
from nilo_node.api.routers.devices import create_devices_router
from nilo_node.api.routers.setup import create_setup_router
from nilo_node.api.routers.access import create_access_router
from nilo_node.api.routers.ssh import create_ssh_router
from nilo_node.api.routers.storage import create_storage_router
from nilo_node.api.routers.sync import create_sync_router
from nilo_node.api.routers.export_ops import create_export_router
from nilo_node.api.routers.test_capture import create_test_capture_router
from nilo_node.api.routers.wifi import create_wifi_router
from nilo_node.api.routers.nilocardmed_device import create_nilocardmed_device_router
from nilo_node.nilocardmed.service import NiloCardmedDeviceService
from nilo_node.bluetooth.manager import BluetoothManager
from nilo_node.camera.manager import CameraManager
from nilo_node.cardmed.service import CardmedService
from nilo_node.backend.client import BackendClient
from nilo_node.backend.upload_queue import UploadQueueService
from nilo_node.config.models import AppConfig
from nilo_node.monitoring.controller import CampaignController
from nilo_node.config.applier import SettingsApplier
from nilo_node.config.runtime_store import RuntimeSettingsStore
from nilo_node.mqtt.service import MqttService
from nilo_node.network.wifi_manager import WifiApManager
from nilo_node.state.repository import StateRepository
from nilo_node.storage.manager import StorageManager
from nilo_node.storage.replication.manager import ReplicationManager
from nilo_node.ingestion.export_orchestrator import ExportOrchestrator
from nilo_node.ingestion.export_queue import ExportQueueService
from nilo_node.test_capture.manager import TestCaptureManager

_SETUP_STATIC = Path(__file__).resolve().parents[1] / "web" / "static"


def create_app(
    node_id: str,
    config: AppConfig,
    campaign_controller: CampaignController,
    storage_manager: StorageManager,
    replication_manager: ReplicationManager,
    camera_manager: CameraManager,
    repo: StateRepository,
    cardmed_service: CardmedService,
    wifi_manager: WifiApManager,
    bluetooth_manager: BluetoothManager,
    backend: BackendClient,
    upload_queue: UploadQueueService,
    mqtt_service: MqttService | None = None,
    config_path: str | None = None,
    settings_store: RuntimeSettingsStore | None = None,
    settings_applier: SettingsApplier | None = None,
    test_capture: TestCaptureManager | None = None,
    export_orchestrator: ExportOrchestrator | None = None,
    export_queue: ExportQueueService | None = None,
    usb_audio_manager: Any | None = None,
    nilocardmed_device: NiloCardmedDeviceService | None = None,
) -> FastAPI:
    app = FastAPI(title="NILO-Node Local API", version=__version__)

    @app.get("/api/v1/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/v1/node/info")
    async def node_info() -> dict[str, Any]:
        campaign = campaign_controller.campaign
        wifi_status = wifi_manager.get_status()
        mqtt_status = mqtt_service.get_status() if mqtt_service else None
        return {
            "node_id": node_id,
            "version": __version__,
            "capture_active": campaign_controller.capture_active,
            "wifi": wifi_status.model_dump(mode="json"),
            "mqtt": mqtt_status.model_dump(mode="json") if mqtt_status else None,
            "setup_portal": "/setup/" if config.local_api.setup_enabled else None,
            "campaign": (
                {
                    "campaign_id": campaign.campaign_id,
                    "campaign_name": campaign.campaign_name,
                    "subject_user_id": campaign.subject_user_id,
                    "status": campaign.status.value,
                }
                if campaign
                else None
            ),
        }

    app.include_router(create_storage_router(config, storage_manager, replication_manager))
    app.include_router(create_sync_router(config, backend, upload_queue))
    app.include_router(create_chunks_router(config, storage_manager, replication_manager))
    app.include_router(
        create_camera_router(config, camera_manager, config_path=config_path)
    )
    app.include_router(create_cardmed_router(config, cardmed_service, settings_store))
    app.include_router(create_bluetooth_router(config, bluetooth_manager))
    if nilocardmed_device is not None:
        app.include_router(create_nilocardmed_device_router(config, nilocardmed_device))
    if usb_audio_manager is not None:
        app.include_router(create_audio_router(config, bluetooth_manager, usb_audio_manager))
    app.include_router(create_wifi_router(config, wifi_manager, config_path=config_path))
    app.include_router(create_access_router(config, settings_store))
    app.include_router(create_ssh_router(config, settings_store))
    if settings_store is not None and settings_applier is not None:
        app.include_router(
            create_setup_router(
                config,
                node_id,
                camera_manager,
                bluetooth_manager,
                wifi_manager,
                settings_store,
                settings_applier,
                mqtt_service,
            )
        )
    app.include_router(
        create_devices_router(
            config,
            repo,
            camera_manager,
            cardmed_service,
            wifi_manager,
            bluetooth_manager,
        )
    )
    if test_capture is not None:
        app.include_router(create_test_capture_router(config, node_id, test_capture))
    if export_orchestrator is not None:
        app.include_router(create_export_router(config, export_orchestrator, export_queue))

    if config.local_api.setup_enabled and _SETUP_STATIC.is_dir():
        app.mount("/setup", StaticFiles(directory=str(_SETUP_STATIC), html=True), name="setup")

    return app
