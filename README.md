# multibooter (USB MultiBoot Studio v1.2.0)

一个跨平台（Windows 10/11 为主，同时兼容 Linux）的**极简圆角纯桌面工具**，支持打包为 **Windows 免安装单文件 `.exe`**。

---

## 核心功能：三大用途自由勾选搭配

你可以单选，也可以**自由多选组合**：

- **多系统安装**：基于 Ventoy 隐藏引导分区，放入多个 Windows / Linux / 救急 ISO 镜像，开机菜单自由切换。
- **随身系统（直接运行）**：
  - **Linux 持久化桌面**：配置 `/persistence/persistence.dat` 与 `ventoy.json`，保存软件、设置与文件。
  - **Windows 随身系统**：支持 **Ventoy + VHD/VHDX 虚拟硬盘**（可与多系统、资料共存）或 **Windows To Go 独立系统盘**。
- **日常纯资料**：
  - 搭配多系统/随身系统时，在剩余空间建立 `/MyFiles/` 资料区，平时插电脑正常存照片、文档和软件。
  - **仅勾选“日常纯资料”时**，不会写入引导分区，直接格式化为普通数据盘，无需 Secure Boot 证书。

---

## v1.2.0 界面与体验优化

- **静默识别 U 盘（无黑框闪烁）**：Windows 下调用系统接口自动隐藏控制台窗口（`CREATE_NO_WINDOW` + `SW_HIDE`）并在后台线程异步扫描，启动、刷新与切换模式全程不弹窗、不卡顿。
- **极简低饱和度圆角界面**：
  - **简易版**：顶部紧凑 U 盘选择条 + **1 选择功能 → 2 准备镜像 → 3 开始制作** 三步渐进式引导，首次打开干净清爽。
  - **一体化镜像中心**：将本地添加、镜像扫描与官方在线下载合二为一，共用同一个默认镜像目录。
  - **设置二级菜单**：集成「简易版 / 高级版」切换、「真实写盘 / 演示模式 / 仅演练」、默认目录及 **一键恢复默认**。
  - **高级版**：全新侧边栏导航（设备与功能 / 分区与格式 / 镜像与校验 / 随身系统 / 引导与证书 / 方案与执行）。
- **Secure Boot 证书指南**：内置 6 步 MOK 证书导入教程、证书检测与常见品牌快捷键表，制作完成自动写入 `安全启动证书导入说明.txt`。

---

## 下载与运行

### 方式一：Windows 绿色免安装便携压缩包（推荐）

前往 [GitHub Releases](https://github.com/NreF-AMB/usb-multiboot-studio/releases) 下载 `multibooter-windows-portable.zip`，解压后目录非常干净，顶层只有两项：
```text
multibooter/
├── multibooter.exe   ← 双击直接打开
└── runtime/          ← 所有依赖库与运行环境全部归拢在此文件夹内
```
- 已采用 `--onedir` 分目录结构，**关闭 UPX 压缩壳和启动自动提权**，大幅降低杀毒软件误报率（仅在真实写盘时按需提示以管理员身份重启）。

> 如果 Windows 11 开启了「智能应用控制」仍拦截未签名 `.exe`，请使用下面的「方式二：官方 Python 运行源码」（自带官方签名，无需关闭系统安全功能）。

### 方式二：从源码运行（Windows / Linux）

需要 Python 3.10+（零第三方运行依赖；Linux 桌面需确认安装 `python3-tk`）。

- **Windows**：双击 `start_windows.bat`（真实写盘请右键“以管理员身份运行”）
- **Linux**：
  ```bash
  ./start_linux.sh
  # 演示模式体验：
  python3 main.py --demo
  ```

---

## 开发与测试

```bash
PYTHONPATH=. pytest -v
ruff check .
```

## License

MIT License. 本仓库不包含任何操作系统镜像或 Ventoy 二进制文件；运行时按需从官方渠道下载。
