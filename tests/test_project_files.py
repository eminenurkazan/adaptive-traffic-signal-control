"""Dosyalar arası tutarlılık: sözleşme, ClickHouse şeması, ayarlar ve Grafana birbirini tutmalı."""
import json
import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]


def read(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


def contract_fields(topic: str) -> list[str]:
    """contracts.md'de '### `topic`' başlığından sonraki ilk JSON örneğinin alanları."""
    section = read("docs/contracts.md").split(f"### `{topic}`", 1)[1]
    return list(json.loads(re.search(r"```json\n(.*?)```", section, re.S).group(1)))


def table_columns(table: str) -> list[str]:
    body = re.search(rf"CREATE TABLE IF NOT EXISTS traffic\.{table}\n\((.*?)\n\)\nENGINE", read("clickhouse/init.sql"), re.S)
    return re.findall(r"^    (\w+)\s+(?!.*ALIAS)\S", body.group(1), re.M)


@pytest.mark.parametrize("topic, table", [("traffic.raw", "raw"), ("traffic.metrics", "metrics"),
                                          ("signal.commands", "commands")])
def test_clickhouse_matches_contract(topic, table):
    fields = contract_fields(topic)
    assert table_columns(f"kafka_{table}") == fields
    assert table_columns(table) == fields + ["ingested_at"]


def test_applied_is_command_plus_apply_fields():
    expected = contract_fields("signal.commands") + contract_fields("signal.applied")
    assert table_columns("kafka_applied") == expected
    assert table_columns("applied") == expected + ["ingested_at"]


def test_compose_settings_are_documented_in_env_example():
    used = set(re.findall(r"\$\{(\w+):?-", read("docker-compose.yml")))
    documented = set(re.findall(r"^(\w+)=", read(".env.example"), re.M))
    assert used - documented == set()


def test_compose_defaults_match_env_example():
    env = dict(re.findall(r"^(\w+)=(.*)$", read(".env.example"), re.M))
    for name, default in re.findall(r"\$\{(\w+):-([^}]*)\}", read("docker-compose.yml")):
        assert env[name].strip() == default, name


def test_dashboard_and_alarm_use_configured_thresholds():
    levels = yaml.safe_load(read("config/thresholds.yaml"))["levels"]
    panels = json.loads(read("grafana/provisioning/dashboards/traffic.json"))["panels"]
    assert len({p["id"] for p in panels}) == len(panels)
    steps = [[s["value"] for s in p["fieldConfig"]["defaults"]["thresholds"]["steps"]]
             for p in panels if p["title"] in ("En yoğun kol kuyruğu (araç)", "Yaklaşım kuyrukları (araç)")]
    assert steps == [[None, levels["q_med"], levels["q_high"]]] * 2

    rule = yaml.safe_load(read("grafana/provisioning/alerting/queue.yaml"))["groups"][0]["rules"][0]
    threshold = next(d["model"] for d in rule["data"] if d["model"].get("type") == "threshold")
    assert threshold["conditions"][0]["evaluator"] == {"type": "gt", "params": [levels["q_high"]]}
