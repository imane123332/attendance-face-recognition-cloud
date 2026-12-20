from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    service_name: str = "service"
    database_url: str = "postgresql+psycopg2://attendance:attendance_pwd@postgres:5432/attendance"
    jwt_secret: str = "change-me-in-prod"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 60

    kafka_bootstrap_servers: str = "kafka:9092"
    kafka_topic_photo_uploaded: str = "attendance.photo.uploaded"
    kafka_topic_face_recognized: str = "attendance.face.recognized"
    kafka_topic_sheet_generated: str = "attendance.sheet.generated"

    storage_backend: str = "local"  # local | swift
    local_storage_path: str = "/data/storage"

    os_auth_url: str = "http://keystone:5000/v3"
    os_auth_version: str = "3"             # "1" = tempauth (tests avec Swift All-In-One)
    os_username: str = "admin"
    os_password: str = "secret"
    os_project_name: str = "admin"
    os_user_domain_name: str = "Default"
    os_project_domain_name: str = "Default"
    os_region_name: str = "RegionOne"
    swift_container_photos: str = "attendance-photos"
    swift_container_references: str = "student-references"

    auth_service_url: str = "http://auth-service:8001"
    student_service_url: str = "http://student-service:8002"
    face_service_url: str = "http://face-recognition-service:8003"
    attendance_service_url: str = "http://attendance-service:8004"

    # Face recognition engine: "huggingface" (default, models from huggingface.co) | "deepface" (legacy)
    face_engine: str = "huggingface"
    hf_detector_repo: str = "opencv/face_detection_yunet"
    hf_detector_file: str = "face_detection_yunet_2023mar.onnx"
    hf_recognizer_repo: str = "opencv/face_recognition_sface"
    hf_recognizer_file: str = "face_recognition_sface_2021dec.onnx"
    hf_revision: str = "main"          # pin a commit sha for reproducible builds
    hf_cache_dir: str = "/models/hf"
    face_detection_score: float = 0.6  # min detector confidence (YuNet default 0.9 misses faces in group photos)
    face_max_side: int = 1920          # downscale bigger photos for detection
    # Max cosine distance to accept a match. Empty = engine default (huggingface 0.637, deepface 0.4)
    face_distance_threshold: float | None = None
    # legacy deepface engine
    face_model_name: str = "Facenet"
    face_detector_backend: str = "opencv"

    smtp_host: str = "mailhog"
    smtp_port: int = 1025
    smtp_from: str = "noreply@attendance.local"

    # --- Securite / RGPD ---
    app_env: str = "dev"                    # dev | production (production refuse les secrets par defaut)
    cors_origins: str = "*"                 # liste separee par des virgules, ex. https://attendance.example.org
    allow_demo_accounts: bool = True        # comptes admin@demo.local / teacher@demo.local (desactiver en prod)
    login_max_failures: int = 5             # verrouillage apres N echecs ...
    login_lockout_seconds: int = 900        # ... pendant 15 min
    keystone_project_name: str = "attendance"
    # role Keystone -> role applicatif (le plus fort l'emporte : admin > teacher > student)
    keystone_role_map: str = "attendance_admin:admin,admin:admin,teacher:teacher,member:student"
    # Retention RGPD en jours (0 = jamais). Non definie : on lit X-Container-Meta-Retention-Days,
    # pose par Terraform sur le conteneur Swift ; a defaut 30 jours (photos) / jamais (references).
    photo_retention_days: int | None = None
    reference_retention_days: int | None = None
    retention_check_interval_seconds: int = 3600

    log_level: str = "INFO"

    class Config:
        env_file = ".env"
        extra = "ignore"

settings = Settings()

DEFAULT_JWT_SECRET = "change-me-in-prod"


def cors_origin_list() -> list[str]:
    return [o.strip() for o in settings.cors_origins.split(",") if o.strip()] or ["*"]


def check_production_settings() -> None:
    """En production, refuser de demarrer avec le secret JWT par defaut."""
    if settings.app_env.lower() == "production" and settings.jwt_secret == DEFAULT_JWT_SECRET:
        raise RuntimeError("JWT_SECRET must be changed when APP_ENV=production")
