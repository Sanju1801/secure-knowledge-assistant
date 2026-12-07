import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))

from generate_api_keys import hash_key, read_existing_hashes, write_setting  # noqa: E402


def test_malformed_multiline_value_is_replaced_with_single_line(tmp_path: Path) -> None:
    env = tmp_path / ".env"
    env.write_text(
        "# comment\n"
        "API_KEY_HASHES_JSON=API_KEY_HASHES_JSON={\n"
        '    "abc":"general",\n'
        '    "def":"hr"}\n'
        "DATABASE_PATH=/app/data/knowledge.db\n",
        encoding="utf-8",
    )

    assert read_existing_hashes(env) == {}

    write_setting(env, '{"abc":"general"}')
    lines = env.read_text(encoding="utf-8").splitlines()
    assert lines == [
        "# comment",
        'API_KEY_HASHES_JSON={"abc":"general"}',
        "DATABASE_PATH=/app/data/knowledge.db",
    ]


def test_valid_value_is_read_and_hash_matches_auth(tmp_path: Path) -> None:
    env = tmp_path / ".env"
    digest = hash_key("example-key")
    env.write_text(f'API_KEY_HASHES_JSON={{"{digest}":"hr"}}\n', encoding="utf-8")

    assert read_existing_hashes(env) == {digest: "hr"}
