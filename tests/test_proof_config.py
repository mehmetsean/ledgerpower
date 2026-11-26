import re

import pytest
from hypothesis import given
from hypothesis import strategies as st

from ledgerpower.proof.config import (
    ConfigError,
    Redactor,
    api_host_name,
    check_url,
    load_config,
)
from tests.proof_support import ENV, SECRET, SENSITIVE, TENANT

URL_MESSAGE = "the environment URL must be https://<name>.dynamics.com"
BOTH = "set both LEDGERPOWER_APP_ID and LEDGERPOWER_CLIENT_SECRET or none"
API = "LEDGERPOWER_API_HOST must be a public https host name"


def exact(message: str) -> str:
    return f"^{re.escape(message)}$"


@pytest.mark.parametrize(
    "url",
    [
        "https://org.crm.dynamics.com",
        "https://org.crm.dynamics.com/",
        "https://org.dynamics.com",
        "https://ORG.CRM4.Dynamics.COM/",
    ],
)
def test_a_dynamics_url_is_accepted(url: str) -> None:
    assert check_url(url) == url.lower().rstrip("/") + "/"


@pytest.mark.parametrize(
    "url",
    [
        "",
        "org.crm.dynamics.com",
        "http://org.crm.dynamics.com",
        "https://dynamics.com",
        "https://.dynamics.com",
        "https://evildynamics.com",
        "https://org.dynamics.com.evil.example",
        "https://org.dynamics.com.",
        "https://org.dynamics.co",
        "https://evil.example/org.dynamics.com",
        "https://evil.example/?x=.dynamics.com",
        "https://evil.example#.dynamics.com",
        "https://org.dynamics.com@evil.example",
        "https://user@org.dynamics.com",
        "https://user:pw@org.dynamics.com",
        "https://evil.example\\@org.dynamics.com",
        "https://evil.example\\.dynamics.com",
        "https://evil.example%2f.dynamics.com",
        "https://org.dynamics.com:443",
        "https://org.dynamics.com:8080",
        "https://org.dynamics.com/path",
        "https://org.dynamics.com?",
        "https://org.dynamics.com#",
        "https://org..dynamics.com",
        "https://-org.dynamics.com",
        "https://org_1.dynamics.com",
        "https://org.dynamıcs.com",
        "https://org。dynamics.com",
        "https://org.dynamics.com\n",
        "https://org.dyna\tmics.com",
        " https://org.dynamics.com",
        "https://[::1].dynamics.com",
        "https://[org.dynamics.com",
        "ftp://org.dynamics.com",
    ],
)
def test_any_other_url_is_refused(url: str) -> None:
    with pytest.raises(ConfigError, match=exact(URL_MESSAGE)):
        check_url(url)


@given(st.text(max_size=60))
def test_an_accepted_url_always_ends_in_dynamics_com(text: str) -> None:
    for url in (text, f"https://{text}", f"https://{text}.dynamics.com"):
        try:
            found = check_url(url)
        except ConfigError:
            continue
        host = found.removeprefix("https://").removesuffix("/")
        assert host.endswith(".dynamics.com")
        assert all(c.isalnum() or c in ".-" for c in host)


def test_config_reads_only_its_variables() -> None:
    config = load_config(ENV)
    assert config.host == "contoso-test.crm4.dynamics.com"
    assert config.secret == SECRET
    assert config.tenant == TENANT


def test_interactive_needs_only_url_and_tenant() -> None:
    names = ("LEDGERPOWER_ENV_URL", "LEDGERPOWER_TENANT_ID")
    config = load_config({n: ENV[n] for n in names})
    assert config.app_id == "" and config.secret == ""


ID = "LEDGERPOWER_{} must be an id (8-4-4-4-12)"
TEXT = "LEDGERPOWER_{} must be 8 or more ASCII characters"
LINK = "LEDGERPOWER_{}_CONNECTION_ID is not a connection id"
MAIL = "LEDGERPOWER_APPROVER_EMAIL is not an email address"


@pytest.mark.parametrize(
    ("name", "value", "message"),
    [
        ("ENV_URL", "", URL_MESSAGE),
        ("TENANT_ID", "", ID.format("TENANT_ID")),
        ("TENANT_ID", "a/../b", ID.format("TENANT_ID")),
        ("APP_ID", "--help", ID.format("APP_ID")),
        ("APP_ID", "", BOTH),
        ("CLIENT_SECRET", "", BOTH),
        ("CLIENT_SECRET", "short", TEXT.format("CLIENT_SECRET")),
        ("CLIENT_SECRET", "line\nbreak-secret", TEXT.format("CLIENT_SECRET")),
        ("API_KEY", "caf\u00e9-key-value", TEXT.format("API_KEY")),
        ("DATAVERSE_CONNECTION_ID", "a b", LINK.format("DATAVERSE")),
        ("APPROVALS_CONNECTION_ID", "--x", LINK.format("APPROVALS")),
        ("APPROVER_EMAIL", "nobody", MAIL),
        ("API_HOST", "localhost", API),
        ("API_HOST", "127.0.0.1", API),
        ("API_HOST", "http://api.contoso.net", API),
        ("API_HOST", "api.contoso.net/x", API),
        ("API_HOST", "ledgerpower-api.example.invalid", API),
        ("API_HOST", "a.net@evil.net", API),
    ],
)
def test_bad_variables_are_refused_without_echo(
    name: str, value: str, message: str
) -> None:
    env = {**ENV, f"LEDGERPOWER_{name}": value}
    with pytest.raises(ConfigError, match=exact(message)) as caught:
        load_config(env)
    assert not value or value not in str(caught.value)


def test_api_host_forms() -> None:
    assert api_host_name("") == ""
    assert api_host_name("https://Api.Contoso.net/") == "api.contoso.net"


def test_redactor_replaces_values_names_and_patterns() -> None:
    redact = Redactor(load_config(ENV))
    redact.learn("Connected as Pat Example\nFriendly Name: Contoso Ltd\n")
    text = (
        "Pat Example of Contoso Ltd (pat@other.example) used "
        "HTTPS://CONTOSO-TEST.CRM4.DYNAMICS.COM/main?x=1 id "
        "ABCDEF01-2345-6789-abcd-ef0123456789 org other.crm.dynamics.com "
        f"tenant {TENANT} secret {SECRET} eyJhbGci.eyJzdWIi.c2ln "
        "file /Users/someone/x"
    )
    assert redact(text) == (
        "<name> of <name> (<user>) used "
        "<environment url>main?x=1 id <id> org <url> "
        "tenant <tenant id> secret <client secret> <token> file <home>/x"
    )


@given(st.text(max_size=40), st.text(max_size=40))
def test_no_known_value_survives(before: str, after: str) -> None:
    redact = Redactor(load_config(ENV))
    redact.add("Pat Example", "<name>")
    redact.add("tttttttt-test-token", "<token>")
    for value in SENSITIVE:
        out = redact(before + value + after).casefold()
        assert value.casefold() not in out
