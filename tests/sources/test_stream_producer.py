import ast
import json
import re
from datetime import UTC, datetime
from pathlib import Path

import pytest
import stream_producer

ROOT = Path(__file__).resolve().parents[2]
PRODUCER_SOURCE = ROOT / "ops" / "stream_producer.py"
REALTIME_KQL = ROOT / "workspace" / "kql" / "03_realtime.kql"
FIXED_NOW = datetime(2026, 12, 11, 8, 30, tzinfo=UTC)


def orders(count=50, **kwargs):
    return list(stream_producer.generate_orders(count, seed=7, clock=lambda: FIXED_NOW, **kwargs))


def kql_table_columns(table):
    text = REALTIME_KQL.read_text(encoding="utf-8")
    body = re.search(rf"\.create-merge table {table} \((.*?)\)", text, re.DOTALL).group(1)
    return [line.split(":")[0].strip() for line in body.strip().splitlines()]


def test_payload_fields_match_kql_table():
    assert kql_table_columns("orders_rt") == list(stream_producer.ORDER_FIELDS)
    for event in orders():
        assert list(event) == list(stream_producer.ORDER_FIELDS)


def test_payload_types_and_ranges():
    for event in orders():
        assert event["event_type"] == "order"
        assert re.fullmatch(r"RT[0-9A-F]{12}", event["order_id"])
        assert event["event_time"] == "2026-12-11T08:30:00.000Z"
        assert (event["company_code"], event["sales_org"], event["sales_office"]) in stream_producer.SALES_UNITS
        assert re.fullmatch(r"C\d{5}", event["customer_id"])
        assert re.fullmatch(r"M\d{5}", event["material_id"])
        assert 50 <= event["quantity_kg"] <= 2000
        assert event["net_sales_eur"] > 0
        json.dumps(event)


def test_generation_is_deterministic_and_unique():
    first, second = orders(), orders()
    assert first == second
    assert len({event["order_id"] for event in first}) == len(first)


def test_spike_every_scales_quantity():
    events = orders(10, spike_every=5)
    assert events[4]["quantity_kg"] >= 500
    assert events[9]["quantity_kg"] >= 500


def test_connection_string_only_from_env():
    with pytest.raises(stream_producer.MissingConnectionString):
        stream_producer.connection_string_from_env({})
    with pytest.raises(stream_producer.MissingConnectionString):
        stream_producer.connection_string_from_env({"FABRIC_ES_CONNECTION_STRING": "  "})
    value = "Endpoint=sb://example.servicebus.windows.net/;SharedAccessKeyName=k;SharedAccessKey=x;EntityPath=es"
    assert stream_producer.connection_string_from_env({"FABRIC_ES_CONNECTION_STRING": value}) == value


def test_cli_has_no_secret_or_file_options():
    options = {option for action in stream_producer.build_parser()._actions for option in action.option_strings}
    assert options == {"-h", "--help", "--rate", "--count", "--seed", "--spike-every", "--dry-run"}
    source = PRODUCER_SOURCE.read_text(encoding="utf-8")
    assert not re.search(r"add_argument\([^)]*(connection|secret|key|file|path)", source, re.IGNORECASE)
    tree = ast.parse(source)
    called = {node.func.id for node in ast.walk(tree) if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)}
    assert "open" not in called
    assert "dotenv" not in source
    assert "SharedAccessKey=" not in source


def test_cli_validates_rate_and_count():
    args = stream_producer.parse_args(["--rate", "2.5", "--count", "10"])
    assert (args.rate, args.count) == (2.5, 10)
    for bad in (["--rate", "0"], ["--count", "-1"]):
        with pytest.raises(SystemExit):
            stream_producer.parse_args(bad)


def test_main_without_env_fails_without_sending(capsys):
    assert stream_producer.main(["--count", "1"], environ={}) == 2
    assert "FABRIC_ES_CONNECTION_STRING" in capsys.readouterr().err


def test_dry_run_needs_no_secret(capsys):
    assert stream_producer.main(["--count", "3", "--seed", "1", "--dry-run"], environ={}) == 0
    lines = capsys.readouterr().out.strip().splitlines()
    assert len(lines) == 3
    assert all(json.loads(line)["event_type"] == "order" for line in lines)
