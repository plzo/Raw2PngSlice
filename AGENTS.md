# RAW 转 PNG 切片工具协作说明

## 范围与不可变约定

- 本目录是独立项目根目录，按用户要求使用 Git 管理并发布到同名 GitHub 仓库；后续初始化、提交、推送及发布均须有用户明确授权，不自动同步。
- Git 提交使用用户现有配置的作者身份；本项目按用户要求不添加助手的署名或 Co-Authored-By。未配置 GPG/SSH 密钥时不声称提交有密码学签名。
- `src/raw_to_png.py` 是转换逻辑及命令行入口；`src/gui.py` 是中文 Tkinter 界面。RAW 按 z-y-x 连续排列，x 方向沿用原版转置输出，不随意更改。
- 不修改其他工具、用户 RAW 或既有 PNG。`data/` 保持用户现有位置，Git 忽略且绝不打入发布包。
- 最新打包规则优先于旧版目录：正式源码 `src/`，回归测试 `tests/`，图标 `assets/`，必要打包脚本与依赖 `build/`，用户说明 `README.md`、`docs/`。
- 全部非必要文件、下载工具、历史包、运行环境、验证结果和 release 产物进入 `local-only/`。临时代理实验允许根目录 `.agent-artifacts/`；两目录均忽略。只保留当前版本和整理前唯一历史 ZIP，不叠加历史目录。

## 构建与测试

- 发布包必须包含 Python、Tcl/Tk、NumPy、Pillow，不要求最终用户安装环境或联网。
- 维护者环境：Windows x64，64 位 Python 3.10+（含可运行的 Tkinter），依赖版本见 `build/requirements.txt`。已使用 Python 3.12.12 / NumPy 2.2.6 / Pillow 12.1.0 / PyInstaller 6.18.0 构建。
- 独立一键入口：根目录 `打包便携版.cmd`、`打包安装版.cmd`。共同调用 `build/one-click.ps1` 自动选择含 Tk 的 Python；需要时在 `local-only/venv` 安装依赖，不修改全局 Python。遵守现有 PowerShell 执行策略，不绕过组织策略。
- 直接构建：`python build/package.py portable` 或 `python build/package.py installer`。`--reuse` 仅复用源码、测试、资源、依赖清单及运行文件哈希一致的已验证运行包。
- 源码回归测试：设置 `PYTHONPATH=src`、`PYTHONDONTWRITEBYTECODE=1` 后运行 `python -m unittest discover -s tests -v`。GUI 自检：`python src/gui.py --self-test local-only/validation/manual`；只用微型合成 RAW，不读取用户数据。
- 输出：`local-only/release/app/` 是扁平运行目录（EXE、`_internal`、说明、许可）；同级 ZIP、安装 EXE、SHA256.txt 为可分发文件。ZIP 不套同名软件文件夹。
- `build/package.py` 执行回归测试、源码 GUI 自检、干净冻结、打包程序自检、便携 ZIP 新目录解压及文件哈希校验。在 PATH 不含 Python、清空个人 Python 环境变量的进程中运行冻结程序。证据位于 `local-only/validation/`，不放正式文档目录。
- 安装包用 NSIS 3.11；优先 `NSIS_EXE`、本地工具或 PATH，缺少时下载至 `local-only/tools`，校验固定 SHA256 后隔离解压。不得从下载目录运行 Python 或将其作为构建工作目录。

## 安装与升级

- 稳定软件名 `RAW转PNG切片工具`，默认 `D:\yang.xie\software\RAW转PNG切片工具`；不能直接把软件文件散放到软件集合根目录。
- NSIS 当前用户安装，不要求管理员；HKCU `Software\Raw2PngSlice` 保存目录与版本，固定卸载标识 `Raw2PngSlice`；新包复用原路径。桌面和开始菜单自动创建快捷方式。更新前关闭软件。
- 便携包解压即可运行，并提供“安装或更新.cmd”及 `update-portable.ps1`，用 HKCU `Software\Raw2PngSlicePortable` 记住自选目录；不删除用户其他文件。两种渠道的安装记录独立，推荐固定一个渠道更新。
- 卸载仅删除构建时枚举的所属文件；不得递归清空用户安装目录。安装升级验证使用 `/TESTMODE` 隔离注册表与快捷方式，避免污染真实安装记录。测试目标只可位于 `local-only/`。
- 完整包验证：`python build/validate_packages.py`，会驱动实际 NSIS 向导并测试记忆目录升级、用户文件保留、卸载，以及便携更新；仅使用独立测试注册表键和 `local-only/validation`，执行前确保两种包均构建成功。GUI 自检截图必须实际查看，不能只依据退出码。
- Windows 扫描器可能在 EXE 自检退出后暂时占用运行目录：构建清理对 `PermissionError` 有限重试；不要以结束其他进程或关闭安全软件解决。PowerShell 会将中文弯引号视为语法引号，中文交互文本用方括号或转义；Windows PowerShell 5.1 的中文脚本必须 UTF-8 BOM，CMD 入口内容保持 ASCII。
- 已验证 2.1.0 在本机 Windows 10 x64 的两类包：7 项转换回归、源码/冻结/解压后 GUI 自检、NSIS 中文向导、指定目录安装、记忆目录覆盖升级、卸载保留用户文件、便携更新。升级用测试目录中的旧版本号和替换主程序模拟，不代表已迁移任意历史版本；测试快捷方式重定向到测试目录，未在真实桌面/开始菜单执行安装。未验证其他电脑或 Windows 版本。
- 自动化安装截图应等待页面完成渲染再截取：NSIS 按钮可能早于页面绘制出现，立即截图会得到空白；不能只凭成功退出码判定视觉正常。
- 用户说明以安装、操作和限制为中心；开发细节维护在本文件。交付明确区分单测、源码 GUI、自检、解压运行、安装/升级及其他电脑验证，不将源码测试当作安装成功。
