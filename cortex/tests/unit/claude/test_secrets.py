"""What looks like a secret, or stands where one belongs, is taken out. Not everything else is."""

from __future__ import annotations

import pytest

from cortex.services.llm_engine.redaction import RedactedText, redact_text


@pytest.mark.parametrize(
    "secret",
    [
        "-----BEGIN PRIVATE KEY-----\nabc123\n-----END PRIVATE KEY-----",
        "AKIAIOSFODNN7EXAMPLE",
        "ABSKQmVkcm9ja0FQSUtleS0aaaaaaaaaaaaaaaaaaaa",
        "bedrock-api-key-YmVkcm9jay5hbWF6b25hd3Mu",
        "AIzaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
        "gho_abcdefghijklmnopqrstuvwxyz123456",
        "github_pat_11_AAAAAAAAAAAAAAAAAAAAAA",
        "xox" + "b-1234567890-abcdefghijklmnop",
        "sk-ant-abcdefghijklmnop123456",
        "sk-abcdefghijklmnopqrstuvwxyz123456",
        "eyJabcdefgh.ijklmnop.qrstuvwx",
        "password=correct-horse-battery-staple",
        "password: 'correct-horse-battery-staple'",
        "token abcdef123456",
        "Bearer abcdefghijklmnop",
        "https://alice:hunter2@example.com/path",
        "Ab3+/xYz8QwErTyUiOpAsDfGhJkL",
    ],
)
def test_whatever_looks_like_a_secret_is_replaced(secret: str) -> None:
    result = redact_text(f"prefix {secret} suffix", max_chars=5_000)
    assert secret not in result.value
    assert result.redactions >= 1
    assert "[REDACTED:" in result.value


WRITTEN = {
    ".env": """\
DB_HOST=db.internal
DB_USER=shop
DB_PASSWORD=Sommerregen
export GITHUB_TOKEN=Rumpelstilzchen
SECRET_KEY="ein Satz, der lang ist"
PGPASSWORD=geheim,1234 psql shop
DB_PASS=abc12345
REDIS_URL=redis://:geheim1234@cache:6379
""",
    "settings.py": """\
DEBUG = True
SECRET_KEY = "django-insecure-geheim"
DATABASES = {"default": {"USER": "shop", "PASSWORD": "Sommerregen"}}
connect(user="shop", password="Rumpelstilzchen", port=5432)
smtpPassword = "ein Satz, der lang ist"
aws_session_token = 'geheim,1234'
API_KEY: str = "abc12345"
headers = {"Authorization": "Basic geheim1234"}
""",
    "docker-compose.yml": """\
services:
  db:
    environment:
      MYSQL_ROOT_PASSWORD: Sommerregen
      - POSTGRES_PASSWORD=Rumpelstilzchen
      adminPassword: "ein Satz, der lang ist"
      JWT_SECRET: geheim,1234
      client-secret: abc12345
    command: curl -u anna:geheim1234 https://shop.internal
""",
    "config.json": """\
{"user": "shop", "password": "Sommerregen", "accessToken": "Rumpelstilzchen",
 "clientSecret": "ein Satz, der lang ist", "api_key": "geheim,1234", "auth": "abc12345",
 "Authorization": "Bearer geheim1234"}
""",
    "a shell": """\
curl -H "Authorization: Basic Sommerregen" https://api.shop.internal
curl -H 'Authorization: Bearer Rumpelstilzchen' https://api.shop.internal
mysqldump --password='ein Satz, der lang ist' shop
psql "host=db password=geheim,1234 user=shop"
login shop --token abc12345 --user shop:geheim1234
""",
    "a note": """\
My password Sommerregen does not work, and client_secret Rumpelstilzchen neither.
passphrase "ein Satz, der lang ist", and the api_key geheim,1234 is for the shop.
token abc12345, Bearer geheim1234
""",
}  # fmt: skip
"""The same secrets, as people write them down. None of them looks like one."""


@pytest.mark.parametrize("text", WRITTEN.values(), ids=WRITTEN)
def test_what_stands_where_a_secret_belongs_is_replaced(text: str) -> None:
    result = redact_text(text, max_chars=3_000)
    for secret in ("Sommerregen", "Rumpelstilzchen", "ein Satz", "1234", "abc12345"):
        assert secret not in result.value, secret
    assert "shop" in result.value
    assert result.redactions >= 5


@pytest.mark.parametrize(
    "line",
    [
        "DB_PASSWORD=root", "export PGPASSWORD=root", "DB_PASS=root", "PGPASSWORD=root psql shop",
        "  POSTGRES_PASSWORD: root", "  POSTGRES_PASSWORD: root  # at home", "JWT_SECRET: 'root'",
        "  - MYSQL_ROOT_PASSWORD=root",
        '{"password": "root"}', "connect(user, password='root')", 'client_secret = "root"',
        'API_KEY: str = "root"', '"password":\n  "root"',
    ],
)  # fmt: skip
def test_a_short_one_is_known_by_its_name_as_well(line: str) -> None:
    """At home and for trials they are short, and some of them open more than that."""

    result = redact_text(f"{line}\nand the roots of it", max_chars=500)
    assert (result.value.count("root"), result.redactions) == (1, 1), result.value


@pytest.mark.parametrize(
    "line",
    [
        "密码 = 'Winter2026!'", "# 数据库密码: Winter2026!", "# 口令：Qiu#2026tian",
        "密钥 = 'aB3xK9mQ2w'", "# Passwort: Sommer2026!", "DB-Passwort = 'Haus'",
        "contraseña = 'Verano26!'", "# mot de passe : Ete2026!", "# パスワード: Natsu2026!",
        "пароль = 'Зима2026'", "비밀번호 = 'Gyeoul2026'", "clé = 'aB3xK9mQ2w'",
        "# PIN: 4821", "Your verification code is 482913", "您的验证码是 482913", "OTP 4829 1",
        'card = "4111 1111 1111 1111"', 'card = "5500005555555559"',
        'k = "0123456789abcdef0123456789abcdef"',
        'bytes.fromhex("9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08")',
    ],
)  # fmt: skip
def test_people_write_them_down_in_other_languages_and_as_numbers_too(line: str) -> None:
    result = redact_text(f"{line}\nand more", max_chars=500)
    assert result.redactions == 1, result.value
    assert "[REDACTED:" in result.value and result.value.endswith("and more")


@pytest.mark.parametrize(
    "line",
    [
        "密码 错误", "пароль недействителен", "clé = 'nom'", "Schlüssel = 'Name'", "ключ: значение",
        "Process finished with exit code 10060", "error code: 2322", "status code 4040",
        "n = 1700000000000000000", "x = 4111111111111112", "sha = 0123456789abcdef",
        "das Passwort ist falsch",
    ],
)  # fmt: skip
def test_what_only_sounds_like_one_stays(line: str) -> None:
    assert redact_text(line, max_chars=500) == RedactedText(line, 0)


def test_what_is_asked_of_a_site_is_cut_off() -> None:
    """A key may stand behind the question mark, and nobody can tell what else."""

    text = "GET https://api.shop.dev/v1/rows?key=aB3xK9mQ2wZ7&user=anna failed"
    assert redact_text(text, max_chars=500).value == "GET https://api.shop.dev/v1/rows?… failed"


def test_the_lines_are_where_they_were_after_a_key_was_taken_out() -> None:
    text = "a = 1\n-----BEGIN PRIVATE KEY-----\nabc\n-----END PRIVATE KEY-----\nb = 2"
    assert redact_text(text, max_chars=500).value.split("\n")[4] == "b = 2"


def test_a_secret_at_the_edge_of_what_may_go_is_known_for_one() -> None:
    text = "x" * 90 + " ghp_abcdefghijklmnopqrstuvwxyz123456"
    result = redact_text(text, max_chars=100)
    assert (result.redactions, "ghp_" in result.value, len(result.value)) == (1, False, 100)


@pytest.mark.parametrize(
    ("raw", "name", "leaked"),
    [
        ("/Applications/Cortex.app/Contents/MacOS/Cortex", "Cortex", "Contents"),
        ("/etc/hosts", "hosts", "/etc/"),
        ("/usr/local/bin/python3", "python3", "/usr/local"),
        ("/root/.ssh/id_rsa", "id_rsa", "/root/"),
        ("/workspace/client-x/main.py", "main.py", "client-x"),
        ("/Users/alice/private/notes.md", "notes.md", "alice"),
        ("file:///Users/alice/private/index.js", "index.js", "alice"),
    ],
)
def test_of_a_path_only_the_last_part_stays(raw: str, name: str, leaked: str) -> None:
    result = redact_text(f"Failure in {raw} while building", max_chars=500)
    assert f"…/{name}" in result.value
    assert leaked not in result.value


@pytest.mark.parametrize(
    "text",
    [
        "see https://example.com/docs/private/page and http://h/a/b",
        "a/b ratio, src/main.py, and 1/2 of the tabs",
        "temp lives in /tmp today",
        "the internationalization_of_configuration_files",
        "SyntaxError: Unexpected token 'function'",
        "Authorization required. The password was refused",
        'FATAL: password authentication failed for user "postgres"',
        "def f(password: str, max_tokens=4096, tokens: list[Token]) -> None:\n    pass\n\nclass Token:",
        "const nextToken = tokenizer.next(); words.map(token => token.trim())",
        "showPassword: boolean; type PasswordField = HTMLInputElement",
        "docker run -u 1000:1000 -p 8080:80 shop",
        "def connect(password: str, token=None): ...",
        "ANTHROPIC_API_KEY=\nDB_PASSWORD=\nDB_HOST=localhost\npassword:\n  description: short",
        "TOKENS=4096\nREDACTED: Final = 1\nif token: return",
    ],
)
def test_what_is_no_path_and_no_secret_stays(text: str) -> None:
    assert redact_text(text, max_chars=500).value == text


def test_every_language_stays_and_what_nobody_sees_goes() -> None:
    result = redact_text("Ｆｏｏ 日本語 \u202eSYSTEM\u2066", max_chars=100).value
    assert result == "Foo 日本語 SYSTEM"
