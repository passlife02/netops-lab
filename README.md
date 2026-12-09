# netops-lab

网络设备的**配置备份 + 变更审计 + 合规巡检**，一条命令跑完，出 Markdown / HTML 报告。

零第三方依赖（纯标准库），Python 3.9+，Windows / Linux 都能跑。

```
python -m netkit demo --workdir out-demo
```

这条命令会起两台**虚拟设备**（内置 telnet 服务端，不需要真机），备份一次，
模拟有人偷改配置，再备份一次，然后把「谁改了哪几行 + 现在有多少风险」写成报告。

---

## 为什么写这个

网络运维每天真正在做的三件事，恰恰是最容易靠人肉和 Excel 撑着的事：

1. **配置有没有人动过** —— 出事时第一句总是「昨天谁改的？改了什么？」
2. **改之前有没有留底** —— 没有基线的备份等于没有备份，恢复时不知道该回到哪一版
3. **现在这套配置合不合规** —— telnet 还开着、SNMP 还是 public/private、VTY 没有 ACL，这些不是考试题，是每周都在发生的失分项

oxidized / rancid 这类工具解决了「备份」，但**变更的可读性**和**合规结论**仍然要靠人看。
这个小工具补的就是后半段：把两份配置解析成「配置块」，只报真正变化的那几行，并对着规则跑一遍体检。

## 一次真实运行

`docs/demo-output.txt` 是原文，这里摘关键几行：

```
== 第 1 次采集（变更前）==
[OK] core-sw1     快照 #1    51 行  sha 01af0772  首次备份
[OK] edge-sw2     快照 #2    37 行  sha 9004a42c  首次备份

== 核心交换机刚被人改了配置（改 VLAN、删 NTP），第 2 次采集 ==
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

注意两个细节：

- **`(全局)`** —— 顶层单行（`vlan batch`、`ntp-service`）不属于任何配置块，
  单独归到全局；否则报告里会出现「块名和被改的行是同一行」这种读起来像 bug 的输出。
- **得分 57** —— 是两台设备的**平均分**，不是合并扣。一台烂设备不该把另一台的好成绩吃掉。

## 能力

| 能力 | 说明 |
| --- | --- |
| 采集 | telnet 登录 → 关分页 → 抓 `display current-configuration`，自动处理 `---- More ----` 翻页；也支持从文件读（离线设备 / 归档配置） |
| 存储 | SQLite 存快照，按设备建时间线，可设基线版本 |
| 变更 | 配置块级结构化 diff，只报变化的行，可导出 patch |
| 巡检 | 10 条规则，覆盖口令、协议、管理面、基础运维四类 |
| 报告 | Markdown + 单文件 HTML（内嵌 CSS），可直接贴进工单或邮件 |

### 10 条规则

| 规则 | 级别 | 问题 | 证据（配置原文） |
| --- | --- | --- | --- |
| R001 | 高 | Telnet 服务开着，口令明文过网 | `telnet server enable` |
| R002 | 高 | SNMP 团体字还是 public / private | `snmp-agent community read public` |
| R003 | 高 | VTY 没有 ACL，管理面等于对全网敞开 | `user-interface vty 0 4` |
| R004 | 高 | 配置里存在明文口令 | `set authentication password simple ...` |
| R005 | 低 | 没配 NTP，日志时间戳互相错位 | - |
| R006 | 中 | 没配 syslog 外送，出事只能本机看 | - |
| R007 | 中 | 没开 BPDU 保护，接错线能把整网 STP 打乱 | - |
| R008 | 中 | 没开 SSH 服务（还停在 telnet） | - |
| R009 | 高 | Console 口没有认证 | `user-interface con 0` |
| R010 | 低 | 接口没有 description，半年后没人知道这根线通向哪 | `interface GigabitEthernet0/0/3` |

得分口径：每台设备 100 分起扣，高 8 / 中 4 / 低 2，扣到 0 为止；整体分取各设备平均。

> 仓库里的 `examples/*.cfg` 是**反例集**，故意留了 telnet、默认团体字、明文口令这些问题，
> 所以 demo 的分数不高 —— 是设计如此，不是工具漏了。

## 用法

```bash
# 1) 采集（inventory 见下）
python -m netkit backup --inventory devices.json --db snapshots.db --note "变更前留存"

# 2) 看某台设备最近两次之间改了什么
python -m netkit diff --db snapshots.db --device core-sw1

# 3) 体检并出报告（同时写同名 .html）
python -m netkit audit --db snapshots.db --out audit.md

# 4) 看每台设备备份到第几版
python -m netkit devices --db snapshots.db
```

`devices.json`：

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

密码不进日志：`Device.public()` 只输出 `{name, site, transport, address}`，
报告里也不会出现账号口令。

## 测试

```bash
PYTHONPATH=. python -m unittest discover -s tests -q
```

70 条用例，覆盖解析、diff、规则（命中 / 不命中各一遍）、存储、telnet 驱动、CLI 端到端。
其中驱动层测试是**对着内置虚拟设备真开 socket** 跑的：登录、分页、错口令、未知命令都过一遍。

> Windows 沙箱里 `%TEMP%` 常常不可写，`tests/_bootstrap.py` 把临时目录重定向到仓库 `_tmp/`；
> 另外 `tempfile.mkdtemp` 会按 0o700 建目录、导致 sqlite 打不开，所以用例目录改成普通 `mkdir`。

## 目录

```
netkit/
  config.py     配置解析（块模型、噪声行过滤、归一化）
  diff.py       结构化 diff（块归属、patch 输出）
  drivers.py    telnet 客户端 + 文件驱动
  vdevice.py    内置虚拟设备（telnet 服务端，带分页）
  store.py      SQLite 快照与基线
  audit.py      10 条巡检规则 + 评分
  report.py     Markdown / HTML 报告
  cli.py        命令行入口
examples/      反例配置 + inventory 示例
docs/          设计说明、demo 输出
tests/         70 条用例
```

## 已知限制（先说清楚，免得问）

- **只做 telnet，不做 SSH**：SSH 需要 paramiko 之类的第三方库，和「零依赖」冲突；
  真要接 SSH，`drivers.py` 里留了 `Device.transport` 的扩展点，加一个分支即可。
- **配置解析是行级块模型，不是语法树**：够用来做 diff 和规则匹配，但做不了「语义等价判断」
  （比如 `port default vlan 10` 和先 undo 再配，会被当成两次变更）。
- **厂商模板目前只写了华为 VRP**：H3C 有大量重叠，Cisco 需要另写一套规则。
- **不做自动回滚**：写回配置是高风险动作，工具只负责「看见」和「报告」。

## License

MIT
