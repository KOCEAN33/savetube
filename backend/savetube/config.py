from functools import cache
from pathlib import Path
from urllib.parse import unquote, urlsplit

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_SCHEMES = ("postgres://", "postgresql://")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="SAVETUBE_", env_file=".env", extra="ignore")

    # A libpq URL. In the cluster it names the PgBouncer Pooler.
    database_url: SecretStr = SecretStr("postgres://savetube@127.0.0.1:5432/savetube")

    archive_root: Path = Path("/archive")
    # A volume on quiet disks for downloads and recordings. Finished ones wait there
    # and move into the tree in batches (`savetube.staging.move_staged`).
    # Unset downloads into the archive's `.incoming/`.
    staging_root: Path | None = None
    static_dir: Path | None = None
    # Cookie profiles, one Netscape cookie file `<name>.txt` each, mounted
    # read-only from a Secret. Every run copies its profile's file into a
    # writable directory first, because yt-dlp writes the cookie jar back.
    cookies_dir: Path | None = None

    # The browser-facing origin. Redirect URIs and the cookie's Secure flag come
    # from here, never from request headers.
    public_url: str = "http://127.0.0.1:8000"
    session_secret: SecretStr = SecretStr("")
    # Seconds from login until the session ends. Also the longest a user
    # removed from the required group keeps access, because the session holds
    # the groups read at login.
    session_max_age: int = 7 * 24 * 3600

    oidc_issuer: str = "https://auth.hiriri.com"
    oidc_client_id: str = ""
    # Unset means a public client with PKCE only.
    oidc_client_secret: SecretStr | None = None
    # A value of the Zitadel `groups` claim. The web role refuses to start
    # without it unless oidc_allow_any_user admits every user the issuer lets
    # through.
    oidc_required_group: str | None = None
    oidc_allow_any_user: bool = False
    # The issuer's in-cluster address, such as http://zitadel.zitadel.svc:8080.
    # The backend's own calls to the issuer go there, with the issuer's Host
    # header. Unset calls the issuer URL.
    oidc_internal_url: str | None = None

    # The savetube Discord channel's webhook. Unset posts nothing.
    discord_webhook_url: SecretStr | None = None

    metrics_port: int = 9090
    # GET /healthz of the worker and the scheduler, served by their asyncio loop.
    health_port: int = 8081
    # The scheduler's internal HTTP API (savetube.scheduler_api): the port it
    # serves, and the address the web calls it at. Cluster-internal, no auth.
    scheduler_api_port: int = 8082
    scheduler_url: str = "http://127.0.0.1:8082"

    log_level: str = "INFO"

    namespace: str = "default"
    recorder_cronjob: str = "savetube-recorder"

    @field_validator("database_url")
    @classmethod
    def _libpq_url(cls, v: SecretStr) -> SecretStr:
        if not v.get_secret_value().startswith(_SCHEMES):
            raise ValueError("SAVETUBE_DATABASE_URL must start with postgres:// or postgresql://")
        return v

    @field_validator("oidc_required_group")
    @classmethod
    def _group(cls, v: str | None) -> str | None:
        return v.strip() or None if v is not None else None

    @field_validator("log_level")
    @classmethod
    def _level(cls, v: str) -> str:
        if v.upper() not in ("DEBUG", "INFO", "WARNING", "ERROR"):
            raise ValueError("SAVETUBE_LOG_LEVEL must be DEBUG, INFO, WARNING or ERROR")
        return v.upper()

    def check_web(self) -> None:
        """Raises ValueError when the web role would admit every user by omission."""
        if self.oidc_required_group is None and not self.oidc_allow_any_user:
            raise ValueError(
                "SAVETUBE_OIDC_REQUIRED_GROUP is not set: set it to the group a user"
                " needs, or set SAVETUBE_OIDC_ALLOW_ANY_USER=true to admit every user"
            )

    @property
    def sqlalchemy_url(self) -> str:
        _, rest = self.database_url.get_secret_value().split("://", 1)
        return f"postgresql+psycopg://{rest}"

    @property
    def conninfo(self) -> str:
        """The libpq URL as given, for procrastinate."""
        return self.database_url.get_secret_value()

    @property
    def secrets(self) -> list[str]:
        """Every secret value, for the log redactor."""
        held = (self.session_secret, self.oidc_client_secret, self.discord_webhook_url)
        values = [s.get_secret_value() for s in held if s is not None]
        password = urlsplit(self.database_url.get_secret_value()).password
        if password:
            # A libpq URL percent-encodes the password, and an error can show either form.
            values += {password, unquote(password)}
        return values

    @property
    def incoming_root(self) -> Path:
        """Recorder outcomes, retried recordings, and staged videos on their way
        into the tree. On the archive's filesystem, so the last step into the
        tree is a rename."""
        return self.archive_root / ".incoming"

    @property
    def download_root(self) -> Path:
        """Where an archive download works, one directory per video, and a
        recording's first attempt, one per job."""
        return self.staging_root / "incoming" if self.staging_root else self.incoming_root

    @property
    def ready_root(self) -> Path | None:
        """Where a finished download or recording waits for the move into the tree,
        or None without staging."""
        return self.staging_root / "ready" if self.staging_root else None


@cache
def get_settings() -> Settings:
    return Settings()
