import hashlib
import hmac
import json
import socket
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

import pytz
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.interval import IntervalTrigger

from app.plugins import _PluginBase
from app.sdk.config import settings
from app.sdk.logging import logger
from app.sdk.network import RequestUtils
from app.schemas.types import NotificationType


class TcDnsDDNS(_PluginBase):
    # 插件名称
    plugin_name = "腾讯云 DDNS"
    # 插件描述
    plugin_desc = "定时检测公网 IP，自动更新腾讯云 DNSPod 解析记录，支持泛域名（* 记录）及 IPv6（AAAA）。"
    # 插件图标
    plugin_icon = "Tencent_cloud_A.png"
    # 插件版本
    plugin_version = "1.0.0"
    # 插件作者
    plugin_author = "dtzsghnr"
    # 作者主页
    author_url = "https://github.com/dtzsghnr"
    # 插件配置项ID前缀
    plugin_config_prefix = "tcdnsddns_"
    # 加载顺序
    plugin_order = 30
    # 可使用的用户级别
    auth_level = 1

    # 私有属性
    _scheduler = None
    _enabled = False
    _secret_id = ""
    _secret_key = ""
    _records = ""
    _interval = 5
    _notify = True
    _onlyonce = False

    def init_plugin(self, config: dict = None):
        if config:
            self._enabled = config.get("enabled")
            self._secret_id = config.get("secret_id") or ""
            self._secret_key = config.get("secret_key") or ""
            self._records = config.get("records") or ""
            self._interval = int(config.get("interval") or 5)
            self._notify = config.get("notify")
            self._onlyonce = config.get("onlyonce")

        # 停止现有任务
        self.stop_service()

        # 启动定时任务 & 立即运行一次
        if self._enabled or self._onlyonce:
            if self._onlyonce:
                logger.info(f"腾讯云 DDNS 服务，立即运行一次")
                self._scheduler = BackgroundScheduler(timezone=settings.TZ)
                self._scheduler.add_job(func=self.__update_dns, trigger='date',
                                        run_date=datetime.now(tz=pytz.timezone(settings.TZ)) + timedelta(seconds=3),
                                        name="腾讯云 DDNS")
                # 关闭一次性开关
                self._onlyonce = False
                self.update_config({
                    "enabled": self._enabled,
                    "secret_id": self._secret_id,
                    "secret_key": self._secret_key,
                    "records": self._records,
                    "interval": self._interval,
                    "notify": self._notify,
                    "onlyonce": False
                })
                if self._scheduler.get_jobs():
                    # 启动服务
                    self._scheduler.print_jobs()
                    self._scheduler.start()

    def get_state(self) -> bool:
        return self._enabled

    @staticmethod
    def get_command() -> List[Dict[str, Any]]:
        pass

    def get_api(self) -> List[Dict[str, Any]]:
        """
        获取插件API
        [{
            "path": "/xx",
            "endpoint": self.xxx,
            "methods": ["GET", "POST"],
            "summary": "API说明"
        }]
        """
        return [
            {
                "path": "/history",
                "endpoint": self.history,
                "methods": ["GET"],
                "summary": "获取DDNS更新历史"
            },
            {
                "path": "/history/clear",
                "endpoint": self.clear_history,
                "methods": ["POST"],
                "summary": "清空DDNS更新历史"
            }
        ]

    def get_service(self) -> List[Dict[str, Any]]:
        """
        注册插件公共服务
        [{
            "id": "服务ID",
            "name": "服务名称",
            "trigger": "触发器：cron/interval/date/CronTrigger.from_crontab()",
            "func": self.xxx,
            "kwargs": {} # 定时器参数
        }]
        """
        if self._enabled and self._interval:
            return [
                {
                    "id": "TcDnsDDNS",
                    "name": "腾讯云 DDNS 更新服务",
                    "trigger": IntervalTrigger(minutes=self._interval),
                    "func": self.__update_dns,
                    "kwargs": {}
                }
            ]
        return []

    def get_form(self) -> Tuple[List[dict], Dict[str, Any]]:
        """
        拼装插件配置页面，需要返回两块数据：1、页面配置；2、数据结构
        """
        return [
            {
                'component': 'VForm',
                'content': [
                    {
                        'component': 'VRow',
                        'content': [
                            {
                                'component': 'VCol',
                                'props': {
                                    'cols': 12,
                                    'md': 4
                                },
                                'content': [
                                    {
                                        'component': 'VSwitch',
                                        'props': {
                                            'model': 'enabled',
                                            'label': '启用插件',
                                        }
                                    }
                                ]
                            },
                            {
                                'component': 'VCol',
                                'props': {
                                    'cols': 12,
                                    'md': 4
                                },
                                'content': [
                                    {
                                        'component': 'VSwitch',
                                        'props': {
                                            'model': 'notify',
                                            'label': 'IP 变化时发送通知',
                                        }
                                    }
                                ]
                            },
                            {
                                'component': 'VCol',
                                'props': {
                                    'cols': 12,
                                    'md': 4
                                },
                                'content': [
                                    {
                                        'component': 'VSwitch',
                                        'props': {
                                            'model': 'onlyonce',
                                            'label': '立即运行一次',
                                        }
                                    }
                                ]
                            }
                        ]
                    },
                    {
                        'component': 'VRow',
                        'content': [
                            {
                                'component': 'VCol',
                                'props': {
                                    'cols': 12,
                                    'md': 6
                                },
                                'content': [
                                    {
                                        'component': 'VTextField',
                                        'props': {
                                            'model': 'secret_id',
                                            'label': 'SecretId',
                                            'placeholder': 'AKID...'
                                        }
                                    }
                                ]
                            },
                            {
                                'component': 'VCol',
                                'props': {
                                    'cols': 12,
                                    'md': 6
                                },
                                'content': [
                                    {
                                        'component': 'VTextField',
                                        'props': {
                                            'model': 'secret_key',
                                            'label': 'SecretKey',
                                            'placeholder': 'xxxx...',
                                            'type': 'password'
                                        }
                                    }
                                ]
                            }
                        ]
                    },
                    {
                        'component': 'VRow',
                        'content': [
                            {
                                'component': 'VCol',
                                'props': {
                                    'cols': 12,
                                    'md': 4
                                },
                                'content': [
                                    {
                                        'component': 'VTextField',
                                        'props': {
                                            'model': 'interval',
                                            'label': '检测间隔（分钟）',
                                            'placeholder': '5'
                                        }
                                    }
                                ]
                            }
                        ]
                    },
                    {
                        'component': 'VRow',
                        'content': [
                            {
                                'component': 'VCol',
                                'content': [
                                    {
                                        'component': 'VTextarea',
                                        'props': {
                                            'model': 'records',
                                            'label': 'DNS 记录列表',
                                            'placeholder': '每行一条完整域名，如：\nexample.com\n*.example.com\nhome.example.com\nhome.example.com AAAA'
                                        }
                                    }
                                ]
                            }
                        ]
                    },
                    {
                        'component': 'VRow',
                        'content': [
                            {
                                'component': 'VCol',
                                'content': [
                                    {
                                        'component': 'VAlert',
                                        'props': {
                                            'type': 'info',
                                            'variant': 'tonal',
                                            'text': '需要在腾讯云控制台「访问管理（CAM）→ API密钥管理」创建密钥，'
                                                    '并授予 QcloudDNSPodFullAccess 权限；域名的 DNS 服务须由腾讯云 DNSPod 托管。'
                                                    '每行填一条完整域名（如 example.com、*.example.com、home.example.com），'
                                                    '自动按托管域名拆分主机记录；IPv6 在行尾加 AAAA；'
                                                    '也支持显式写法：顶级域名 主机记录 [类型]，如 example.com home A。'
                                        }
                                    }
                                ]
                            }
                        ]
                    }
                ]
            }
        ], {
            "enabled": False,
            "secret_id": "",
            "secret_key": "",
            "records": "",
            "interval": 5,
            "notify": True,
            "onlyonce": False
        }

    def get_page(self) -> List[dict]:
        """
        拼装插件详情页面，需要返回页面配置，同时附带数据
        """
        # 查询最新检测状态
        history = self.get_data('current') or {}
        if not history:
            return [
                {
                    'component': 'div',
                    'text': '暂无数据',
                    'props': {
                        'class': 'text-center',
                    }
                }
            ]
        return [
            {
                'component': 'VDataTableVirtual',
                'props': {
                    'class': 'text-sm',
                    'headers': [
                        {'title': '域名', 'key': 'fqdn', 'sortable': True},
                        {'title': '类型', 'key': 'type', 'sortable': True},
                        {'title': '当前 IP', 'key': 'ip', 'sortable': False},
                        {'title': '状态', 'key': 'status', 'sortable': True},
                        {'title': '检测时间', 'key': 'update_time', 'sortable': True},
                    ],
                    'items': list(history.values()),
                    'height': '30rem',
                    'density': 'compact',
                    'fixed-header': True,
                    'hide-no-data': True,
                    'hover': True,
                }
            }
        ]

    def stop_service(self):
        """
        停止服务
        """
        try:
            if self._scheduler:
                self._scheduler.remove_all_jobs()
                if self._scheduler.running:
                    self._scheduler.shutdown()
                self._scheduler = None
        except Exception as e:
            print(str(e))

    def history(self):
        """
        获取DDNS更新历史
        """
        current = self.get_data('current') or {}
        return list(current.values())

    def clear_history(self):
        """
        清空DDNS更新历史
        """
        self.del_data('current')
        return {"success": True}

    def __update_dns(self):
        """
        检测公网IP并更新DNS解析记录
        """
        if not self._secret_id or not self._secret_key:
            logger.warning(f"SecretId/SecretKey 未配置，跳过本次检测")
            return

        parsed = self._parse_records(self._records)
        if not parsed:
            logger.warning(f"记录列表为空，跳过本次检测")
            return

        need_v4 = any(rec["type"] == "A" for rec in parsed)
        need_v6 = any(rec["type"] == "AAAA" for rec in parsed)

        ipv4 = self._get_public_ip(v6=False) if need_v4 else None
        ipv6 = self._get_public_ip(v6=True) if need_v6 else None

        if need_v4 and not ipv4:
            logger.error(f"公网 IPv4 获取失败，跳过本次更新")
            return
        if need_v6 and not ipv6:
            logger.error(f"公网 IPv6 获取失败，跳过本次更新")
            return

        # 完整域名需要按托管域名列表拆成顶级域名 + 主机记录
        if any(not rec["domain"] for rec in parsed):
            try:
                zones = self._list_domains()
            except Exception as e:
                logger.error(f"获取 DNSPod 托管域名列表失败：{str(e)}")
                return
            for rec in parsed:
                if rec["domain"]:
                    continue
                rec["domain"], rec["rr"] = self._resolve_zone(rec["fqdn"], zones)

        # 所有检查过的记录（无论是否变化）
        all_checked: List[dict] = []
        # 仅本次有实际变更的记录（用于通知）
        updated: List[dict] = []
        now_str = datetime.now(tz=pytz.timezone(settings.TZ)).strftime("%Y-%m-%d %H:%M:%S")

        for rec in parsed:
            ip = ipv4 if rec["type"] == "A" else ipv6
            fqdn = rec["fqdn"]
            if not rec["domain"]:
                logger.warning(f"未在 DNSPod 托管域名中匹配到 {fqdn}，跳过该记录")
                all_checked.append({
                    "fqdn": fqdn, "type": rec["type"],
                    "ip": ip, "status": "失败", "update_time": now_str,
                })
                continue
            try:
                changed = self._upsert(rec["domain"], rec["rr"], rec["type"], ip)
                status = "已更新" if changed else "无变化"
                all_checked.append({
                    "fqdn": fqdn, "type": rec["type"],
                    "ip": ip, "status": status, "update_time": now_str,
                })
                if changed:
                    updated.append(all_checked[-1])
                    logger.info(f"记录已更新：{fqdn} {rec['type']} {ip}")
                else:
                    logger.debug(f"记录无变化：{fqdn} {rec['type']} {ip}")
            except Exception as e:
                all_checked.append({
                    "fqdn": fqdn, "type": rec["type"],
                    "ip": ip, "status": "失败", "update_time": now_str,
                })
                logger.error(f"记录更新失败：{fqdn} {rec['type']}，{str(e)}")

        # 保存每条记录的最新状态（覆盖旧值）
        if all_checked:
            current: dict = self.get_data('current') or {}
            for item in all_checked:
                current[f"{item['fqdn']}|{item['type']}"] = item
            self.save_data('current', current)

        # 发送通知
        if updated and self._notify:
            blocks = []
            for item in updated:
                type_label = "IPv4" if item["type"] == "A" else "IPv6"
                blocks.append(f"{item['fqdn']}（{type_label}）\n{item['ip']}")
            self.post_message(mtype=NotificationType.Plugin,
                              title="🌐 腾讯云 DDNS 已更新",
                              text="以下记录已同步新 IP：\n\n" + "\n\n".join(blocks) + "\n\n查看详情")

    @staticmethod
    def _fqdn(rr: str, domain: str) -> str:
        """
        拼装完整域名
        """
        return domain if rr == "@" else f"{rr}.{domain}"

    @staticmethod
    def _parse_records(raw: str) -> List[Dict[str, str]]:
        """
        解析记录配置，支持两种写法（每行一条）：
        完整域名 [类型]：home.example.com、*.example.com、example.com
        顶级域名 主机记录 [类型]：example.com home AAAA
        """
        result = []
        for line in raw.splitlines():
            line = line.split("#")[0].strip()
            if not line:
                continue
            parts = line.split()
            # 完整域名写法，顶级域名后续按托管域名列表自动匹配
            if len(parts) == 1 or (len(parts) == 2 and parts[1].upper() in ("A", "AAAA")):
                if "." in parts[0]:
                    result.append({
                        "fqdn": parts[0],
                        "domain": "",
                        "rr": "",
                        "type": parts[1].upper() if len(parts) == 2 else "A",
                    })
                    continue
            # 显式写法：顶级域名 主机记录 [类型]
            if len(parts) in (2, 3):
                rec_type = parts[2].upper() if len(parts) == 3 else "A"
                if rec_type in ("A", "AAAA"):
                    domain, rr = parts[0], parts[1]
                    result.append({
                        "fqdn": TcDnsDDNS._fqdn(rr, domain),
                        "domain": domain,
                        "rr": rr,
                        "type": rec_type,
                    })
                    continue
            logger.warning(f"忽略无效配置行: {line!r}，格式：完整域名 或 顶级域名 主机记录 [类型]")
        return result

    @staticmethod
    def _resolve_zone(fqdn: str, zones: List[str]) -> Tuple[str, str]:
        """
        把完整域名按最长后缀匹配托管域名，拆成 (顶级域名, 主机记录)
        """
        name = fqdn.strip(".").lower()
        for zone in sorted(zones, key=len, reverse=True):
            if name == zone:
                return zone, "@"
            if name.endswith("." + zone):
                return zone, name[:-(len(zone) + 1)]
        return "", ""

    def _list_domains(self) -> List[str]:
        """
        查询账号下托管的全部域名
        """
        resp = self._tc_request("DescribeDomainList", {
            "Type": "ALL",
            "Offset": 0,
            "Limit": 3000,
        })
        return [item.get("Name", "").lower()
                for item in resp.get("DomainList") or [] if item.get("Name")]

    @staticmethod
    def _get_public_ip(v6: bool = False) -> Optional[str]:
        """
        从多个公共端点轮询获取公网 IPv4 或 IPv6 地址，首个成功即返回
        """
        sources_v4 = [
            "https://api4.ipify.org",
            "https://ipv4.icanhazip.com",
            "https://myexternalip.com/raw",
            "https://ipecho.net/plain",
        ]
        sources_v6 = [
            "https://api6.ipify.org",
            "https://ipv6.icanhazip.com",
            "https://6.ident.me",
        ]
        sources = sources_v6 if v6 else sources_v4
        validate = TcDnsDDNS._is_valid_ipv6 if v6 else TcDnsDDNS._is_valid_ipv4
        label = "IPv6" if v6 else "IPv4"

        for url in sources:
            try:
                res = RequestUtils().get_res(url)
                if not res:
                    continue
                ip = res.text.strip()
                if validate(ip):
                    logger.debug(f"检测到公网 {label}: {ip}（来源: {url}）")
                    return ip
                logger.debug(f"{url} 返回无效 {label}: {ip!r}")
            except Exception as e:
                logger.debug(f"{label} 检测源不可用: {url} — {str(e)}")

        logger.warning(f"所有 {label} 检测源均不可用")
        return None

    @staticmethod
    def _is_valid_ipv4(ip: str) -> bool:
        try:
            socket.inet_pton(socket.AF_INET, ip)
            return True
        except Exception:
            return False

    @staticmethod
    def _is_valid_ipv6(ip: str) -> bool:
        try:
            socket.inet_pton(socket.AF_INET6, ip)
            return True
        except Exception:
            return False

    # ── 腾讯云 DNSPod API（TC3-HMAC-SHA256 签名）──

    _api_host = "dnspod.tencentcloudapi.com"
    _api_version = "2021-03-23"
    _api_service = "dnspod"
    _api_content_type = "application/json; charset=utf-8"

    def _tc_authorization(self, payload: str, timestamp: int) -> str:
        """
        计算 TC3-HMAC-SHA256 签名，与官方 SDK 算法一致
        """
        date = datetime.fromtimestamp(timestamp, tz=timezone.utc).strftime("%Y-%m-%d")

        def _hmac(key: bytes, msg: str) -> bytes:
            return hmac.new(key, msg.encode("utf-8"), hashlib.sha256).digest()

        payload_hash = hashlib.sha256(payload.encode("utf-8")).hexdigest()
        canonical_headers = f"content-type:{self._api_content_type}\nhost:{self._api_host}\n"
        signed_headers = "content-type;host"
        canonical_request = (
            f"POST\n/\n\n{canonical_headers}\n{signed_headers}\n{payload_hash}"
        )
        credential_scope = f"{date}/{self._api_service}/tc3_request"
        string_to_sign = (
            "TC3-HMAC-SHA256\n"
            f"{timestamp}\n"
            f"{credential_scope}\n"
            f"{hashlib.sha256(canonical_request.encode('utf-8')).hexdigest()}"
        )
        secret_date = _hmac(("TC3" + self._secret_key).encode("utf-8"), date)
        secret_service = _hmac(secret_date, self._api_service)
        secret_signing = _hmac(secret_service, "tc3_request")
        signature = hmac.new(secret_signing, string_to_sign.encode("utf-8"), hashlib.sha256).hexdigest()
        return (
            f"TC3-HMAC-SHA256 Credential={self._secret_id}/{credential_scope}, "
            f"SignedHeaders={signed_headers}, Signature={signature}"
        )

    def _tc_request(self, action: str, params: Dict[str, Any]) -> dict:
        """
        调用腾讯云 DNSPod API
        签名要求请求体字节精确一致，因此用标准库直接发送
        """
        payload = json.dumps(params)
        timestamp = int(datetime.now(timezone.utc).timestamp())
        req = urllib.request.Request(
            f"https://{self._api_host}",
            data=payload.encode("utf-8"),
            headers={
                "Authorization": self._tc_authorization(payload, timestamp),
                "Content-Type": self._api_content_type,
                "Host": self._api_host,
                "X-TC-Action": action,
                "X-TC-Timestamp": str(timestamp),
                "X-TC-Version": self._api_version,
                "X-TC-Language": "zh-CN",
                "User-Agent": "MoviePilot-TcDnsDDNS/1.0",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                body = json.loads(resp.read().decode())
        except urllib.error.HTTPError as e:
            # 读取响应体以获取腾讯云返回的详细错误信息
            try:
                err_body = json.loads(e.read().decode())
                err = err_body.get("Response", {}).get("Error", {})
                code = err.get("Code", str(e.code))
                msg = err.get("Message", e.reason)
            except Exception:
                code, msg = str(e.code), e.reason
            raise RuntimeError(f"HTTP {e.code} — {code}: {msg}") from e
        except urllib.error.URLError as e:
            raise RuntimeError(f"网络请求失败: {e.reason}") from e
        result = body.get("Response", body)
        if "Error" in result:
            err = result["Error"]
            raise RuntimeError(f"{err.get('Code', '')}: {err.get('Message', '')}")
        return result

    def _list_records(self, domain: str, rr: str, rec_type: str) -> List[dict]:
        """
        查询域名下指定主机头和类型的解析记录
        """
        resp = self._tc_request("DescribeRecordList", {
            "Domain": domain,
            "SubDomain": rr,
            "RecordType": rec_type,
            "Limit": 3000,
            "ErrorOnEmpty": "no",
        })
        return resp.get("RecordList") or []

    def _add_record(self, domain: str, rr: str, rec_type: str, value: str):
        """
        新建解析记录（线路「默认」、TTL 600）
        """
        self._tc_request("CreateRecord", {
            "Domain": domain,
            "SubDomain": rr,
            "RecordType": rec_type,
            "RecordLine": "默认",
            "Value": value,
            "TTL": 600,
        })
        logger.info(f"新建 DNS 记录：{self._fqdn(rr, domain)} {rec_type} {value}")

    def _update_record(self, domain: str, rec: dict, rr: str, rec_type: str, value: str):
        """
        更新解析记录，保留原记录的线路、TTL、状态、权重和备注
        """
        params: Dict[str, Any] = {
            "Domain": domain,
            "RecordId": rec["RecordId"],
            "SubDomain": rr,
            "RecordType": rec_type,
            "RecordLine": rec.get("Line") or "默认",
            "Value": value,
            "TTL": rec.get("TTL") or 600,
            "Status": rec.get("Status") or "ENABLE",
        }
        if rec.get("LineId"):
            params["RecordLineId"] = rec["LineId"]
        if rec.get("Weight") is not None:
            params["Weight"] = rec["Weight"]
        if rec.get("Remark"):
            params["Remark"] = rec["Remark"]
        self._tc_request("ModifyRecord", params)

    def _upsert(self, domain: str, rr: str, rec_type: str, new_ip: str) -> bool:
        """
        创建或更新 DNS 记录，更新所有匹配的记录，返回是否发生变更
        """
        records = self._list_records(domain, rr, rec_type)
        # SubDomain 过滤后仍做精确匹配，防止大小写差异
        matched = [
            rec for rec in records
            if rec.get("Name", "").lower() == rr.lower() and rec.get("Type") == rec_type
        ]
        if not matched:
            self._add_record(domain, rr, rec_type, new_ip)
            return True
        changed = False
        for rec in matched:
            if rec.get("Value") == new_ip:
                continue
            self._update_record(domain, rec, rr, rec_type, new_ip)
            changed = True
        return changed
