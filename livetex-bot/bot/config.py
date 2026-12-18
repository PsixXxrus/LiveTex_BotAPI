from typing import Self
from urllib.parse import urlsplit

from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_prefix="LIVETEX_", env_file_encoding="utf-8",
        extra="ignore", str_strip_whitespace=True, hide_input_in_errors=True,
    )
    dry_run: bool = True
    base_url: str = "https://bot-api.livetex.ru"
    token: SecretStr = SecretStr("")
    webhook_secret: SecretStr = SecretStr("")
    group_id: str = ""
    operator_id: str = ""

    @model_validator(mode="after")
    def check_config(self) -> Self:
        url = urlsplit(self.base_url)
        if (url.scheme != "https" or not url.hostname or url.username is not None
                or url.query or url.fragment):
            raise ValueError("LIVETEX_BASE_URL должен быть базовым HTTPS-адресом")
        if not self.dry_run and not self.token.get_secret_value().strip():
            raise ValueError("Для отправки запросов нужен LIVETEX_TOKEN")
        key = self.webhook_secret.get_secret_value()
        if key and (not key.isascii() or not key.isprintable() or key.strip() != key):
            raise ValueError("Задайте секрет из печатных ASCII-символов без пробелов по краям")
        return self
