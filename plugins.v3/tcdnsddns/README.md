# 腾讯云 DDNS

定时检测公网 IP，自动更新腾讯云 DNSPod 解析记录。支持 IPv4（A）、IPv6（AAAA）、
根域（@）、泛域名（*）和任意子域名，可同时维护多条记录。

## 准备工作

1. 域名的 DNS 服务必须由腾讯云 DNSPod 托管（域名解析在腾讯云云解析中管理）。
2. 在腾讯云控制台「访问管理（CAM）→ API密钥管理」创建密钥，得到 `SecretId` / `SecretKey`。
3. 为该密钥授予 `QcloudDNSPodFullAccess` 权限。

## 配置项

| 配置项 | 默认值 | 说明 |
| --- | --- | --- |
| 启用插件 | 关闭 | 开启后按检测间隔定时更新解析记录 |
| IP 变化时发送通知 | 开启 | 记录实际发生更新时推送通知 |
| 立即运行一次 | 关闭 | 保存后约 3 秒立即执行一次检测，执行后自动恢复为关闭 |
| SecretId | 空 | 腾讯云 CAM API 密钥 SecretId |
| SecretKey | 空 | 腾讯云 CAM API 密钥 SecretKey |
| 检测间隔（分钟） | 5 | 最小 1 分钟 |
| DNS 记录列表 | 空 | 每行一条，格式见下 |

## DNS 记录列表格式

每行一条**完整域名**，会自动按 DNSPod 托管域名拆分主机记录。空行和 `#` 之后的注释会被忽略。

```text
example.com            # example.com 根域 IPv4
*.example.com          # *.example.com 泛域名 IPv4
home.example.com       # home.example.com IPv4
home.example.com AAAA  # home.example.com IPv6
```

- 域名的 DNS 服务须由腾讯云 DNSPod 托管，否则无法匹配到托管域名。
- 记录类型写在行尾：`A`（IPv4，缺省）或 `AAAA`（IPv6）。
- 也支持显式写法：`顶级域名 主机记录 [类型]`，如 `example.com home A`（根域主机记录填 `@`，泛域名填 `*`）。

## 行为说明

- 记录不存在时自动创建（线路「默认」、TTL 600）；已存在但值不同时更新。
- 修改已有记录时保留原有线路、TTL、启用状态、权重和备注。
- 同一主机记录与类型下的多条记录（不同线路）都会同步为当前 IP。
- 详情页展示每条记录的最新状态（已更新 / 无变化 / 失败）。
