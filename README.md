# MULTIBOOTER (USB MultiBoot Studio v1.3.0)

一个跨平台（Windows 10/11 为主，同时兼容 Linux）的**极简圆角纯桌面 U 盘/移动硬盘多合一工具**，提供绿色免安装便携压缩包。

> **⚠️ 当前项目状态（WIP）**
> - **界面与交互**：简易版三步引导、高级版侧边栏、浅色/深色/跟随系统主题、中英多语言框架、一体镜像中心与设置菜单已完成并持续打磨。
> - **核心写盘功能（尚未完全实测可用）**：真实 U 盘分区写入（Ventoy 调用）、Windows To Go / VHDX 脚本执行、Linux 持久化镜像挂载以及实际重启引导流程**目前尚未在多台真实物理电脑与 U 盘上完成端到端实测**。
> - 使用真实 U 盘操作前**务必提前备份重要资料**，并建议先在「设置」中开启 **演示模式 / 仅演练模式** 熟悉流程与生成方案。欢迎在 Issues 反馈实测问题！

---

## 核心功能

- **三大用途自由勾选组合**：
  - **多系统安装**：基于 Ventoy 隐藏引导分区，放入多个 Windows / Linux / PE ISO 镜像，开机菜单切换。
  - **随身系统（直接运行）**：支持 **Linux 持久化桌面**（`/persistence/persistence.dat`）、**Windows VHD/VHDX 虚拟硬盘**（可与多系统、资料共存）及 **Windows To Go 独立盘**（独占整盘）。
  - **日常纯资料**：保留 `/MyFiles/` 资料区；**仅选纯资料**时不写入引导分区，直接格式化为普通数据盘。
- **PE / 官方系统镜像中心**：
  - 统一默认镜像目录，合并「添加本地文件 / 扫描目录 / 下载官方镜像」。
  - 内置 **微PE工具箱 (WePE v2.3 x64)**、**Hiren's BootCD PE (Win11 PE)**、SystemRescue、Ubuntu 24.04 LTS、Linux Mint 22、Debian Live、Arch Linux、Fedora、Windows 11/10。
- **外观主题 & 可扩展多语言**：
  - 在「设置」中支持 **跟随系统 / 浅色 / 深色** 切换（低饱和度圆角极简风）。
  - 内置 **简体中文 (`zh_CN`) / English (`en_US`)**。采用 JSON 语言包自动发现机制：**后期新增语言只需往 `usb_studio/locales/` 放入 `<lang>.json`**（包含 `"_meta": {"code": "...", "name": "..."}`），无需改代码。
- **Secure Boot 证书指南**：内置 6 步 MOK 导入步骤、U 盘证书检测及品牌 BIOS/启动菜单快捷键对照表。
- **静默识别 U 盘**：Windows 下后台异步调用并隐藏控制台窗口（`CREATE_NO_WINDOW` + `SW_HIDE`），无 PowerShell 黑框闪烁。

---

## 下载与运行

### 方式一：Windows 绿色免安装便携压缩包（推荐）

前往 [GitHub Releases](https://github.com/NreF-AMB/usb-multiboot-studio/releases) 下载 `multibooter-windows-portable.zip`，解压后顶层仅包含：
```text
multibooter/
├── multibooter.exe   ← 双击打开
└── runtime/          ← 所有依赖库与语言包归拢在此
```
- 采用 `--onedir` 分目录结构，关闭 UPX 压缩壳和启动自动提权（仅在真实写盘时按需提示以管理员身份重启）。
- 若 Windows 11 开启了「智能应用控制」仍拦截未签名 `.exe`，请使用下面的「方式二：官方 Python 运行源码」。

### 方式二：从源码运行（Windows / Linux）

需要 Python 3.10+（零第三方运行依赖；Linux 桌面需 `python3-tk`）。

- **Windows**：双击 `start_windows.bat`
- **Linux**：`./start_linux.sh`（或 `python3 main.py --demo`）

---

## 开发与测试

```bash
PYTHONPATH=. pytest -v
ruff check .
```

## License

MIT License. 本仓库不包含任何操作系统镜像、PE 文件或 Ventoy 二进制文件；运行时按需从官方渠道获取。
