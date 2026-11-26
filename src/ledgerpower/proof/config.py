import re
from collections.abc import Mapping
from dataclasses import dataclass
from urllib.parse import urlsplit

PREFIX = "LEDGERPOWER_"
SUFFIX = ".dynamics.com"
GUID = re.compile(
    r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
)
LABEL = re.compile(r"[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?")
EMAIL = re.compile(r"[A-Za-z0-9._%+'#-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+")
MIN_SECRET = 8
PATTERNS = (
    (re.compile(r"[A-Za-z][A-Za-z0-9+.-]*://[^\s\"'<>]+"), "<url>"),
    (EMAIL, "<user>"),
    (re.compile(r"[A-Za-z0-9.-]+\.(dynamics|onmicrosoft)\.com", re.I), "<url>"),
    (GUID, "<id>"),
    (re.compile(r"eyJ[A-Za-z0-9_-]+(\.[A-Za-z0-9_-]+)+"), "<token>"),
    (re.compile(r"(/Users|/home)/[^/\s\"']+"), "<home>"),
)
NAMES = re.compile(
    r"(?im)(?:connected (?:to\.*|as)|friendly name:|unique name:|user:)[ \t]*(.+?)[ \t]*$"
)


class ConfigError(Exception):
    pass


@dataclass(frozen=True)
class Config:
    url: str
    tenant: str
    app_id: str = ""
    secret: str = ""
    dataverse_connection: str = ""
    approvals_connection: str = ""
    approver: str = ""
    api_host: str = ""
    api_key: str = ""

    @property
    def host(self) -> str:
        return self.url.removeprefix("https://").rstrip("/")

    def hidden(self) -> list[tuple[str, str]]:
        pairs = [
            (self.url, "<environment url>"),
            (self.host, "<environment host>"),
            (self.host.split(".")[0], "<environment name>"),
            (self.tenant, "<tenant id>"),
            (self.app_id, "<application id>"),
            (self.secret, "<client secret>"),
            (self.dataverse_connection, "<dataverse connection id>"),
            (self.approvals_connection, "<approvals connection id>"),
            (self.approver, "<approver email>"),
            (self.api_host, "<api host>"),
            (self.api_key, "<api key>"),
        ]
        return sorted([p for p in pairs if p[0]], key=lambda p: -len(p[0]))


def host_name(text: str) -> bool:
    labels = text.split(".")
    return len(labels) >= 2 and all(LABEL.fullmatch(x) for x in labels)


def check_url(text: str) -> str:
    message = "the environment URL must be https://<name>.dynamics.com"
    plain = text.isascii() and text.isprintable()
    if not plain or any(c in text for c in " \\%?#"):
        raise ConfigError(message)
    try:
        parts = urlsplit(text)
        host = parts.hostname or ""
    except ValueError:
        raise ConfigError(message) from None
    if parts.scheme != "https" or parts.path not in ("", "/"):
        raise ConfigError(message)
    if parts.netloc.lower() != host or not host_name(host):
        raise ConfigError(message)
    if not host.endswith(SUFFIX):
        raise ConfigError(message)
    return f"https://{host}/"


def api_host_name(text: str) -> str:
    if not text:
        return ""
    host = text.removeprefix("https://").rstrip("/").lower()
    last = host.split(".")[-1]
    reserved = ("invalid", "local", "localhost", "internal", "test", "example")
    if not host_name(host) or last in reserved or last.isdigit():
        raise ConfigError(f"{PREFIX}API_HOST must be a public https host name")
    return host


def load_config(env: Mapping[str, str]) -> Config:
    def read(name: str) -> str:
        return env.get(PREFIX + name, "")

    url = check_url(read("ENV_URL"))
    for name in ("TENANT_ID", "APP_ID"):
        value = read(name)
        if (value or name == "TENANT_ID") and not GUID.fullmatch(value):
            raise ConfigError(f"{PREFIX}{name} must be an id (8-4-4-4-12)")
    if bool(read("APP_ID")) != bool(read("CLIENT_SECRET")):
        raise ConfigError(f"set both {PREFIX}APP_ID and {PREFIX}CLIENT_SECRET or none")
    for name in ("CLIENT_SECRET", "API_KEY"):
        value = read(name)
        plain = value.isascii() and value.isprintable()
        if value and (len(value) < MIN_SECRET or not plain):
            raise ConfigError(
                f"{PREFIX}{name} must be {MIN_SECRET} or more ASCII characters"
            )
    for name in ("DATAVERSE_CONNECTION_ID", "APPROVALS_CONNECTION_ID"):
        value = read(name)
        if value and not re.fullmatch(r"[A-Za-z0-9_-]{8,128}", value):
            raise ConfigError(f"{PREFIX}{name} is not a connection id")
    if read("APPROVER_EMAIL") and not EMAIL.fullmatch(read("APPROVER_EMAIL")):
        raise ConfigError(f"{PREFIX}APPROVER_EMAIL is not an email address")
    return Config(
        url=url,
        tenant=read("TENANT_ID"),
        app_id=read("APP_ID"),
        secret=read("CLIENT_SECRET"),
        dataverse_connection=read("DATAVERSE_CONNECTION_ID"),
        approvals_connection=read("APPROVALS_CONNECTION_ID"),
        approver=read("APPROVER_EMAIL"),
        api_host=api_host_name(read("API_HOST")),
        api_key=read("API_KEY"),
    )


class Redactor:
    def __init__(self, config: Config) -> None:
        self.pairs = config.hidden()

    def add(self, value: str, placeholder: str) -> None:
        if len(value) >= 3:
            self.pairs.append((value, placeholder))
            self.pairs.sort(key=lambda p: -len(p[0]))

    def learn(self, output: str) -> None:
        for found in NAMES.finditer(output):
            self.add(found.group(1), "<name>")

    def shown(self, text: str) -> str:
        for value, placeholder in self.pairs:
            text = re.sub(re.escape(value), placeholder, text, flags=re.IGNORECASE)
        return text

    def __call__(self, text: str) -> str:
        text = self.shown(text)
        for pattern, placeholder in PATTERNS:
            text = pattern.sub(placeholder, text)
        return text
