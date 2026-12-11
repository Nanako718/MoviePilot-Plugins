"""TcDnsDDNS V3 的元数据一致性、导入边界和核心逻辑测试。"""

from __future__ import annotations

import ast
import json
from pathlib import Path

from app.plugins.tcdnsddns import TcDnsDDNS


ROOT = Path(__file__).parents[3]
PLUGIN_SOURCE = ROOT / "plugins.v3" / "tcdnsddns" / "__init__.py"


def _make_plugin() -> TcDnsDDNS:
    """构造不触发宿主插件管理器的最小实例。"""
    plugin = object.__new__(TcDnsDDNS)
    plugin._enabled = True
    plugin._secret_id = "AKIDtest"
    plugin._secret_key = "secrettest"
    plugin._records = ""
    plugin._interval = 5
    plugin._notify = True
    plugin._onlyonce = False
    return plugin


def test_v3_metadata_matches_index() -> None:
    """插件类版本、索引版本与最新历史记录必须一致。"""
    package = json.loads((ROOT / "package.v3.json").read_text(encoding="utf-8"))
    metadata = package["TcDnsDDNS"]

    assert TcDnsDDNS.plugin_version == "1.0.0"
    assert metadata["version"] == TcDnsDDNS.plugin_version
    assert metadata["system_version"] == ">=3.0.0"
    assert "v1.0.0" in metadata["history"]
    assert TcDnsDDNS.__name__ == "TcDnsDDNS"
    assert PLUGIN_SOURCE.parent.name == TcDnsDDNS.__name__.lower()


def test_v3_has_no_legacy_host_imports() -> None:
    """V3 插件只允许稳定 SDK 入口，不得引入旧兼容路径和宿主 ORM。"""
    tree = ast.parse(PLUGIN_SOURCE.read_text(encoding="utf-8"))
    forbidden_roots = ("app.core", "app.helper", "app.utils", "app.db.models", "app.sdk._legacy")

    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            assert not node.module.startswith(forbidden_roots), node.module
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert not alias.name.startswith(forbidden_roots), alias.name


def test_parse_records_defaults_and_filters() -> None:
    """记录解析支持完整域名与显式两种写法，跳过注释和非法行。"""
    raw = (
        "example.com @ A\n"
        "example.com * \n"
        "example.com home AAAA\n"
        "# 注释行\n"
        "\n"
        "example.com bad CNAME\n"
        "onlydomain\n"
        "home.example.com\n"
        "home.example.com AAAA\n"
    )
    assert TcDnsDDNS._parse_records(raw) == [
        {"fqdn": "example.com", "domain": "example.com", "rr": "@", "type": "A"},
        {"fqdn": "*.example.com", "domain": "example.com", "rr": "*", "type": "A"},
        {"fqdn": "home.example.com", "domain": "example.com", "rr": "home", "type": "AAAA"},
        {"fqdn": "home.example.com", "domain": "", "rr": "", "type": "A"},
        {"fqdn": "home.example.com", "domain": "", "rr": "", "type": "AAAA"},
    ]


def test_resolve_zone_matches_longest_hosted_domain() -> None:
    """完整域名按最长后缀匹配托管域名，拆出主机记录。"""
    zones = ["dtzcloud.top", "example.co.uk"]
    assert TcDnsDDNS._resolve_zone("dtzcloud.top", zones) == ("dtzcloud.top", "@")
    assert TcDnsDDNS._resolve_zone("*.dtzcloud.top", zones) == ("dtzcloud.top", "*")
    assert TcDnsDDNS._resolve_zone("home.dtzcloud.top", zones) == ("dtzcloud.top", "home")
    assert TcDnsDDNS._resolve_zone("a.b.example.co.uk", zones) == ("example.co.uk", "a.b")
    assert TcDnsDDNS._resolve_zone("unknown.top", zones) == ("", "")


def test_fqdn_formats_root_and_subdomain() -> None:
    """根域输出域名本身，其余输出前缀拼接。"""
    assert TcDnsDDNS._fqdn("@", "example.com") == "example.com"
    assert TcDnsDDNS._fqdn("home", "example.com") == "home.example.com"
    assert TcDnsDDNS._fqdn("*", "example.com") == "*.example.com"


def test_upsert_creates_record_when_missing() -> None:
    """记录不存在时走创建，返回发生变更。"""
    plugin = _make_plugin()
    calls: list[tuple[str, dict]] = []

    def fake_request(action: str, params: dict) -> dict:
        calls.append((action, params))
        return {"RecordList": []} if action == "DescribeRecordList" else {"RecordId": 1}

    plugin._tc_request = fake_request  # type: ignore[method-assign]

    assert plugin._upsert("example.com", "home", "A", "1.2.3.4") is True
    assert calls[0][0] == "DescribeRecordList"
    assert calls[1] == (
        "CreateRecord",
        {
            "Domain": "example.com",
            "SubDomain": "home",
            "RecordType": "A",
            "RecordLine": "默认",
            "Value": "1.2.3.4",
            "TTL": 600,
        },
    )


def test_upsert_skips_when_value_unchanged() -> None:
    """值已是最新时不发起修改，返回无变更。"""
    plugin = _make_plugin()
    calls: list[tuple[str, dict]] = []

    def fake_request(action: str, params: dict) -> dict:
        calls.append((action, params))
        return {
            "RecordList": [
                {"RecordId": 10, "Name": "home", "Type": "A", "Value": "1.2.3.4",
                 "Line": "默认", "TTL": 600},
            ]
        }

    plugin._tc_request = fake_request  # type: ignore[method-assign]

    assert plugin._upsert("example.com", "home", "A", "1.2.3.4") is False
    assert [action for action, _ in calls] == ["DescribeRecordList"]


def test_upsert_modifies_and_preserves_record_attributes() -> None:
    """更新已有记录时保留线路、TTL、状态、权重和备注。"""
    plugin = _make_plugin()
    calls: list[tuple[str, dict]] = []

    def fake_request(action: str, params: dict) -> dict:
        calls.append((action, params))
        return {
            "RecordList": [
                {"RecordId": 10, "Name": "home", "Type": "A", "Value": "9.9.9.9",
                 "Line": "电信", "LineId": "10=1", "TTL": 120,
                 "Status": "DISABLE", "Weight": 66, "Remark": "主线路"},
            ]
        }

    plugin._tc_request = fake_request  # type: ignore[method-assign]

    assert plugin._upsert("example.com", "home", "A", "1.2.3.4") is True
    assert calls[1] == (
        "ModifyRecord",
        {
            "Domain": "example.com",
            "RecordId": 10,
            "SubDomain": "home",
            "RecordType": "A",
            "RecordLine": "电信",
            "Value": "1.2.3.4",
            "TTL": 120,
            "Status": "DISABLE",
            "RecordLineId": "10=1",
            "Weight": 66,
            "Remark": "主线路",
        },
    )


def test_upsert_updates_only_stale_records() -> None:
    """多条记录时只更新值过期的那条。"""
    plugin = _make_plugin()
    calls: list[tuple[str, dict]] = []

    def fake_request(action: str, params: dict) -> dict:
        calls.append((action, params))
        return {
            "RecordList": [
                {"RecordId": 1, "Name": "home", "Type": "A", "Value": "1.2.3.4",
                 "Line": "默认", "TTL": 600},
                {"RecordId": 2, "Name": "home", "Type": "A", "Value": "5.5.5.5",
                 "Line": "默认", "TTL": 600},
            ]
        }

    plugin._tc_request = fake_request  # type: ignore[method-assign]

    assert plugin._upsert("example.com", "home", "A", "1.2.3.4") is True
    modified = [params for action, params in calls if action == "ModifyRecord"]
    assert [params["RecordId"] for params in modified] == [2]


def test_authorization_follows_tc3_shape() -> None:
    """Authorization 必须是 TC3-HMAC-SHA256 结构且签名是 64 位十六进制。"""
    plugin = _make_plugin()
    auth = plugin._tc_authorization("{}", 1751000000)

    assert auth.startswith("TC3-HMAC-SHA256 Credential=AKIDtest/2025-06-27/dnspod/tc3_request")
    assert "SignedHeaders=content-type;host" in auth
    signature = auth.rsplit("Signature=", 1)[1]
    assert len(signature) == 64
    assert all(ch in "0123456789abcdef" for ch in signature)


def test_service_and_api_are_stable() -> None:
    """服务 ID 稳定，动态 API 路径固定。"""
    plugin = _make_plugin()

    services = plugin.get_service()
    assert services and services[0]["id"] == "TcDnsDDNS"

    api = {item["path"]: item for item in plugin.get_api()}
    assert set(api) == {"/history", "/history/clear"}
    assert plugin.get_command() is None
