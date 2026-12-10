# netops-lab · 网络配置备份与合规巡检

<p align="center">
<b>面向中小规模网络的配置备份、变更审计与合规巡检工具：一条命令完成采集、比对、体检，输出 Markdown / HTML 报告。</b>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/license-MIT-blue.svg" alt="License">
  <img src="https://img.shields.io/badge/version-1.0.0-green.svg" alt="Version">
  <img src="https://img.shields.io/badge/python-3.9%2B-blue.svg" alt="Python">
  <img src="https://img.shields.io/badge/deps-none-success.svg" alt="No dependencies">
  <img src="https://img.shields.io/badge/tests-70%20passed-brightgreen.svg" alt="Tests">
  <img src="https://img.shields.io/badge/platform-Windows%20%7C%20Linux-lightgrey.svg" alt="Platform">
</p>

## 项目是什么

一个纯标准库实现的网络运维命令行工具，解决三件事：**设备配置有没有被改过、改之前有没有留底、当前配置合不合规**。

面向两类使用者：

- **网络运维 / 驻场工程师** —— 定期跑一次备份与巡检，出报告直接贴进工单或周报。
- **需要做配置审计的团队** —— 把变更范围收敛到具体几行、把合规结论固化成 10 条可复核的规则。

零第三方依赖（Python 3.9+），Windows / Linux 均可运行；不接入任何管理平台，也不写回设备。

## 为什么开发这个项目

网络运维日常的三件事，恰恰最容易靠人肉和 Excel 撑着：

1. **配置有没有人动过** —— 排障时第一句总是「昨天谁改的、改了哪几行」
2. **改之前有没有留底** —— 没有基线的备份等于没有备份，回滚时不知道该回到哪一版
3. **当前配置合不合规** —— telnet 还开着、SNMP 团体字还是 public/private、VTY 没有 ACL

oxidized / rancid 这类工具解决了「备份」，但**变更的可读性**与**合规结论**仍要靠人看。这个工具补的是后半段：把两份配置解析成「配置块」，只报真正变化的那几行，并对规则跑一遍体检。

## 项目目标

1. **可读**：变更按配置块归位，一行一条，能直接贴进变更单
2. **可复查**：每台设备按时间线留快照，任何一次变更都能定位到具体行
3. **可执行**：巡检结论落到「哪条规则、哪个配置块、哪一行原文」，而不是一句「有风险」

## ✨ 核心功能

| 功能 | 描述 |
|---|---|
| 采集 | telnet 登录 → 关闭分页 → 抓取 `display current-configuration`，自动处理 `---- More ----` 翻页 |
| 离线采集 | `file` 驱动直接读归档配置，无需设备在线 |
| 存储 | SQLite 按设备建快照时间线，支持设定基线版本 |
| 变更审计 | 配置块级结构化 diff，只输出变化的行，可导出 patch |
| 合规巡检 | 10 条规则，覆盖口令、协议、管理面、基础运维四类 |
| 报告输出 | Markdown + 单文件 HTML（内嵌 CSS），可直接贴入工单或邮件 |
| 密钥保护 | `Device.public()` 只输出 `{name, site, transport, address}`，账号口令不进日志与报告 |

## 运行效果

`python -m netkit demo --workdir out-demo` 会起两台**虚拟设备**（内置 telnet 服务端，不需要真机），备份一次、模拟有人偷改配置、再备份一次，随后输出报告：

```
== 第 1 次采集（变更前）==
[OK] core-sw1     快照 #1    51 行  sha 01af0772  首次备份
[OK] edge-sw2     快照 #2    37 行  sha 9004a42c  首次备份

== 核心交换机刚被改过（改 VLAN、删 NTP），第 2 次采集 ==
[OK] core-sw1     快照 #3    50 行  sha 877393d2  2 行新增 / 3 行删除，涉及 2 个配置块

--- core-sw1#1
+++ core-sw1#3
@@ (全局) @@
-vlan batch 10 30
+vlan batch 10 20 30
-ntp-service unicast-server 10.10.10.10
@@ interface GigabitEthernet0/0/1 @@
- port default vlan 10
+ port default vlan 20

设备 2 台，风险 16 条，合规得分 57（有风险）
```

两个实现细节值得说明：

- **`(全局)`**：顶层单行（`vlan batch`、`ntp-service`）不属于任何配置块，单独归入全局；否则报告会出现「块名与改动行是同一行」的错位输出。
- **得分 57**：取两台设备的**平均分**，不是合并扣分——单台设备的问题不应该被另一台的高分抵消。

完整输出见 [`docs/demo-output.txt`](docs/demo-output.txt)。

## 巡检规则

| 规则 | 级别 | 问题 | 证据（配置原文） |
|---|---|---|---|
| R001 | 高 | Telnet 服务开启，口令明文过网 | `telnet server enable` |
| R002 | 高 | SNMP 团体字仍为 public / private | `snmp-agent community read public` |
| R003 | 高 | VTY 未配置 ACL，管理面暴露 | `user-interface vty 0 4` |
| R004 | 高 | 配置中存在明文口令 | `set authentication password simple ...` |
| R005 | 低 | 未配置 NTP，日志时间戳错位 | - |
| R006 | 中 | 未配置 syslog 外送 | - |
| R007 | 中 | 未开启 BPDU 保护 | - |
| R008 | 中 | 未开启 SSH 服务 | - |
| R009 | 高 | Console 口无认证 | `user-interface con 0` |
| R010 | 低 | 接口缺少 description | `interface GigabitEthernet0/0/3` |

评分口径：每台设备 100 分起扣，高 8 / 中 4 / 低 2，扣至 0 为止；整体分取各设备平均。

> `examples/*.cfg` 是**反例集**，故意保留 telnet、默认团体字、明文口令等问题，因此 demo 得分偏低——属于设计预期。

## 技术栈

| 技术 | 用途 |
|---|---|
| Python 3.9+（标准库） | 全部实现，无第三方依赖 |
| `socket` | telnet 客户端与虚拟设备服务端 |
| `sqlite3` | 快照与基线存储 |
| `difflib` | 配置块内行级差异 |
| `argparse` | 子命令式 CLI |

## 环境要求

- Python 3.9 及以上
- 采集真机时需能访问设备的 telnet 端口（默认 23）
- 仅做离线分析时无需网络

## 安装与运行

```bash
git clone https://github.com/passlife02/netops-lab.git
cd netops-lab

# 无需真机，起虚拟设备跑一次完整流程
python -m netkit demo --workdir out-demo
```

运行后在 `out-demo/` 下得到 `audit.md`、`audit.html`、`snapshots.db`。

## 用法

```bash
# 1) 采集（inventory 见下）
python -m netkit backup --inventory devices.json --db snapshots.db --note "变更前留存"

# 2) 查看某台设备最近两次之间改了什么
python -m netkit diff --db snapshots.db --device core-sw1

# 3) 体检并出报告（同时写同名 .html）
python -m netkit audit --db snapshots.db --out audit.md

# 4) 查看每台设备已备份到第几版
python -m netkit devices --db snapshots.db
```

## 项目结构

```
netops-lab/
├── netkit/
│   ├── config.py     配置解析（块模型、噪声行过滤、归一化）
│   ├── diff.py       结构化 diff（块归属、patch 输出）
│   ├── drivers.py    telnet 客户端 + 文件驱动
│   ├── vdevice.py    内置虚拟设备（telnet 服务端，带分页）
│   ├── store.py      SQLite 快照与基线
│   ├── audit.py      10 条巡检规则 + 评分
│   ├── report.py     Markdown / HTML 报告
│   └── cli.py        命令行入口
├── examples/         反例配置 + inventory 示例
├── docs/             设计说明、demo 输出
├── tests/            70 条用例
└── README.md
```

## ⚙️ 配置说明

`devices.json` 的字段：

| 字段 | 必填 | 说明 |
|---|---|---|
| `name` | 是 | 设备标识，用于快照与报告 |
| `transport` | 是 | `telnet` 或 `file` |
| `host` / `port` | telnet | 管理地址与端口，默认 23 |
| `username` / `password` | telnet | 登录凭据，不进日志与报告 |
| `file` | file | 归档配置路径 |
| `site` | 否 | 位置描述，出现在报告中 |

```json
{
  "devices": [
    {"name": "core-sw1", "host": "10.20.0.1", "port": 23,
     "transport": "telnet", "username": "netops", "password": "***",
     "site": "总部机房 A01"},
    {"name": "edge-sw2", "transport": "file",
     "file": "examples/edge-sw2.cfg", "site": "车间接入 3F"}
  ]
}
```

## 运行测试

```bash
PYTHONPATH=. python -m unittest discover -s tests -q
```

70 条用例覆盖解析、diff、规则（命中与不命中各一遍）、存储、telnet 驱动与 CLI 端到端；驱动层测试对着内置虚拟设备真开 socket，覆盖登录、分页、错误口令、未知命令。

> Windows 下 `%TEMP%` 可能不可写，`tests/_bootstrap.py` 将临时目录重定向到仓库 `_tmp/`；`tempfile.mkdtemp` 按 0o700 建目录会导致 sqlite 无法打开，因此用例目录改为普通 `mkdir`。

## 已知限制

- **仅支持 telnet**：SSH 依赖第三方库，与「零依赖」冲突；`drivers.py` 保留了 `Device.transport` 扩展点，新增分支即可接入。
- **解析是行级块模型，不是语法树**：足以支撑 diff 与规则匹配，但无法判断语义等价（例如 `port default vlan 10` 与先 undo 再配，会被视为两次变更）。
- **厂商模板目前覆盖华为 VRP**：H3C 可复用大部分规则，Cisco 需另写一套。
- **不做自动回滚**：写回配置属高风险动作，本工具只负责采集、比对与报告。

## 路线图

**已完成**

- telnet 采集（分页处理）与文件驱动
- SQLite 快照时间线与基线
- 配置块级 diff 与 patch 导出
- 10 条巡检规则 + 每设备评分
- Markdown / HTML 报告
- 70 条单元测试

**计划中**

- SSH 传输（`asyncssh` / `paramiko` 可选依赖）
- Cisco IOS 规则模板
- 定时任务与变更告警推送

## 贡献指南

欢迎提交 Issue 与 Pull Request：

1. 新增规则请同时补「命中」与「不命中」两个用例
2. 提交前运行 `PYTHONPATH=. python -m unittest discover -s tests -q`，确保 70 条全部通过
3. 提交信息使用 `feat:` / `fix:` / `docs:` / `chore:` 前缀

## License

[MIT](LICENSE) © 2026 passlife02

## ⭐ 支持项目

如果这个项目对你有帮助，欢迎 Star、分享或提交改进建议。

- **Issues**：报告 bug、提出规则补充
- **Discussions**：讨论巡检规则设计与厂商适配
