# USB MultiBoot Studio

一个跨平台（Windows 10/11 为主，同时兼容 Linux）的**纯桌面界面（无命令行）一盘多用 U 盘 / 移动硬盘制作工具**，支持打包为 **Windows 免安装单文件 `.exe`**。

---

## 核心功能：三大用途自由勾选搭配

你可以只选一项，也可以**任意多选组合**：

- **💿 多系统安装**：基于 Ventoy 隐藏引导分区，放入多个 Windows / Linux / 救急 ISO 镜像，开机菜单自由切换。
- **🚀 随身系统（直接运行）**：
  - **Linux 持久化桌面**：配置 `/persistence/persistence.dat` 与 `ventoy.json`，保存软件、设置与文件。
  - **Windows 随身系统（二选一）**：
    - **Ventoy + VHD/VHDX 虚拟硬盘**：可与【多系统安装】和【日常纯资料】同时共存。
    - **Windows To Go 独立系统盘**：独占整盘运行随身 Windows（自动检测并阻止与“多系统安装”冲突）。
- **🗂️ 日常纯资料**：
  - 搭配多系统/随身系统时，在剩余空间建立 `/MyFiles/` 资料区，平时插电脑正常存照片、文档和软件。
  - **仅勾选“日常纯资料”时**，不会写入引导分区，直接生成普通 `exFAT`/`NTFS`/`FAT32` 数据盘格式化方案，无需 Secure Boot 证书。

---

## 界面亮点

- **傻瓜版（一键简易制作）**：选 U 盘 → 勾选功能卡片 → 添加/下载镜像 → 一键制作。
- **高级版（全部自定义设置）**：分区表 (`GPT`/`MBR`)、文件系统 (`exFAT`/`NTFS`/`FAT32`/`EXT4`)、卷标、保留空间、无损安装/升级、Linux 持久化参数（发行版卷标预设 / 文件系统 / `autosel`）、Windows VHD/WTG 与 Win11 TPM/内存/BypassNRO 绕过、菜单语言/树形视图/搜索目录/超时、`ventoy.json` 实时预览与导出、SHA-256 校验。
- **镜像上传 + 在线直链下载**：支持导入本地 `.iso`/`.vhd`/`.vhdx`/`.wim`/`.img`；内置 Ubuntu、Linux Mint、Debian Live、Arch、SystemRescue、Fedora、Windows 11/10 目录（Linux/救急盘支持直链解析、断点续传、速度与 ETA 进度条；Windows 提供微软官网直达及自定义直链下载）。
- **Secure Boot（安全启动）证书引导**：内置 6 步 MOK 证书导入教程、U 盘证书检测、常见电脑品牌 BIOS / 启动菜单快捷键对照表；制作完成自动在 U 盘根目录写入 `安全启动证书导入说明.txt`。
- **多重安全保护**：自动识别 USB 存储，硬拦截系统盘/引导盘，默认隐藏非 USB 磁盘；内置 **演示模式** 与 **Dry-Run 演练模式**。

---

## 使用方式

### 方式一：Windows 免安装单文件 `.exe`（推荐）

推送到 GitHub 后，**GitHub Actions**（`.github/workflows/build-exe.yml`）会在 `windows-latest` 环境自动打包生成免安装单文件版：

- **下载产物**：`USB-MultiBoot-Studio.exe`（双击直接运行，无需安装 Python，自动请求管理员权限）
- 下载的文件与演练输出目录会自动保存在 `.exe` 同级目录下（便携式设计，随盘走）。
- **本地 Windows 自助打包**：也可以直接双击运行仓库内的 `build_exe_windows.bat`，生成 `dist\USB-MultiBoot-Studio.exe`。

### 方式二：直接从源码运行（Windows / Linux）

需要 Python 3.10+（零第三方运行依赖；Linux 桌面需确认安装 `python3-tk`）。

- **Windows**：双击 `start_windows.bat`（真实写盘请右键“以管理员身份运行”）
- **Linux**：
  ```bash
  ./start_linux.sh
  # 或开启演示模式安全体验：
  python3 main.py --demo
  ```

---

## 目录结构

```text
usb-multiboot-studio/
├── main.py                         # 纯 GUI 启动入口
├── usb_multiboot_studio.spec       # PyInstaller 免安装单文件 EXE 配置
├── build_exe_windows.bat           # Windows 本地一键打包 EXE 脚本
├── start_windows.bat               # Windows 源码启动器
├── start_linux.sh                  # Linux 源码启动器
├── .github/workflows/build-exe.yml # 自动测试 + 构建 Windows 免安装 EXE
├── usb_studio/
│   ├── core/
│   │   ├── models.py               # 数据模型与三大自由组合功能 FeatureSelection
│   │   ├── usb_detector.py         # Windows/Linux USB 识别与系统盘拦截
│   │   ├── iso_catalog.py          # 官方系统镜像目录与直链解析器
│   │   ├── downloader.py           # 断点续传下载器、SHA-256 校验、Ventoy 解压
│   │   ├── ventoy.py               # Ventoy 命令生成、ventoy.json 与持久化镜像
│   │   ├── windows_portable.py     # Windows VHDX 与 Windows To Go 脚本生成器
│   │   ├── secure_boot.py          # Secure Boot MOK 证书检查与导入指南
│   │   ├── planner.py              # 全组合方案校验、容量估算与目录布局
│   │   └── builder.py              # Dry-Run 演练、纯资料盘、WTG 与 Ventoy 执行器
│   └── gui/
│       └── app.py                  # Tkinter 纯桌面界面（傻瓜版 + 高级版）
└── tests/
    └── test_usb_studio.py          # 自动化测试套件
```

---

## 安全提示

- 首次安装 Ventoy、Windows To Go 或格式化纯资料盘都会清空目标 U 盘数据，请提前备份并核对设备容量与型号。
- **随身运行 Windows** 建议优先使用 **USB 3.2 Gen2 移动固态硬盘 (PSSD)**。
- **Linux 持久化**：Linux 可直接生成 ext4/xfs `.dat` 文件；Windows 原生不支持格式化 ext4，会引导下载 Ventoy 官方预制镜像。

## 开发与测试

```bash
PYTHONPATH=. pytest -v
ruff check .
```

## License

MIT License. 本仓库不包含任何操作系统镜像或 Ventoy 二进制文件；运行时按需从官方渠道下载。
