from prometheus_client import Counter, Gauge

UPLOAD_BYTES = Counter("transfer_upload_bytes_total", "Bytes recibidos en cargas")
DOWNLOAD_BYTES = Counter("transfer_download_bytes_total", "Bytes servidos desde el backend (no incluye X-Accel)")
UPLOAD_ERRORS = Counter("transfer_upload_errors_total", "Errores de carga", ["reason"])
DOWNLOADS = Counter("transfer_downloads_total", "Descargas contabilizadas", ["kind"])
TRANSFERS_CREATED = Counter("transfer_created_total", "Transferencias creadas", ["source"])
ACTIVE_UPLOADS = Gauge("transfer_active_uploads", "Chunks en recepción")
ACTIVE_DOWNLOADS = Gauge("transfer_active_downloads", "Descargas en curso servidas por el backend")

STORAGE_MAX = Gauge("transfer_storage_max_bytes", "Capacidad máxima efectiva")
STORAGE_USED = Gauge("transfer_storage_used_bytes", "Espacio usado")
STORAGE_RESERVED = Gauge("transfer_storage_reserved_bytes", "Espacio reservado")
STORAGE_FS_FREE = Gauge("transfer_storage_fs_free_bytes", "Espacio libre del sistema de archivos")
STORAGE_AVAILABLE = Gauge("transfer_storage_available", "1 si el disco está disponible")
TRANSFERS_BY_STATUS = Gauge("transfer_transfers", "Transferencias por estado", ["status"])
PENDING_PURGE = Gauge("transfer_pending_purge", "Transferencias terminadas con archivos aún en disco")
WORKER_LAST_RUN = Gauge("transfer_worker_last_run_timestamp", "Última pasada del worker (epoch)")
WORKER_OK = Gauge("transfer_worker_healthy", "1 si el worker ejecutó recientemente")
