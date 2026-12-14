# WorkBuddy Switch

**WorkBuddy 多账号快速切换工具** —— 一键换号，自动校验账号文件与共享会话。

![界面预览](docs/screenshot.png)

---

## 为什么需要它

WorkBuddy 切换账号的常规流程是：退出登录 → 重新登录 → 输密码 / 扫码 / 收验证码。如果你有多个账号（工作号、个人号、测试号、国内版 + 海外版），每天来回切换几次，光是登录就能耗掉不少时间。

这个工具把「切换」压缩成一次点击：**关掉 WorkBuddy → 写入目标账号的登录态 → 自动重新打开**，全程几秒。

它同时处理了一个更隐蔽的问题：WorkBuddy 在版本升级中改过账号存储路径（旧路径 `CodeBuddyExtension/.../auth` → 新路径 `~/.workbuddy/auth`），导致按旧路径写入的工具"提示切换成功但实际没生效"。本工具用**目录联接（junction）**把两条路径绑到同一个物理目录，从根上消除这种分叉，并提供一键自愈。

---

## 功能

| 功能 | 说明 |
|---|---|
| **账号卡片墙** | 一账号一张卡片，头像 / 平台 / UID / Token 有效期一目了然，当前账号绿色高亮 |
| **一键切换** | 关闭 WorkBuddy → 写入账号文件 → 自动启动，全程约 3~8 秒 |
| **仅写入** | 只改账号文件不重启，下次打开 WorkBuddy 时生效，不打断当前对话 |
| **保存当前** | 在 WorkBuddy 里登录新账号后，点一下即可存入列表（支持新增与刷新 token） |
| **自愈修复** | 校验并重建存储联接、共享本地会话、同步会话列表快照 |
| **双平台** | 国内版（cn）与海外版（ai）独立管理，各自对应不同的账号文件与客户端 |
| **账号管理** | 右键卡片（或点卡片右下角「···」）可重命名显示名、从列表移除 |

---

## 安装

### 方式一：安装包（推荐）

下载 `WorkBuddySwitch-Setup-1.1.0.exe`，双击运行，选择安装位置即可。

安装器会：
- 把程序复制到 `%LOCALAPPDATA%\Programs\WorkBuddySwitch`
- 创建桌面与开始菜单快捷方式
- 写入标准卸载登记（设置 → 应用 里可见）

无需管理员权限，不会写系统目录。

### 方式二：绿色版

下载 `WorkBuddySwitch-1.1.0.exe`，放到任意目录双击运行，不写注册表。

### 方式三：从源码运行

```bash
python -m pip install PySide6
python src/app.py
```

### 方式四：自己打包

```bash
python -m pip install PySide6 pyinstaller
python build.py            # 同时产出主程序与安装器
python build.py app        # 只打主程序
python build.py setup      # 只打安装器（需主程序已存在）
```

产物在 `dist/`。

---

## 使用

### 第一次用

1. 打开 WorkBuddy 并登录一个账号
2. 打开 WorkBuddy Switch —— 首启动会自动把当前登录账号存进列表
3. 想加更多账号？在 WorkBuddy 里退出登录、换号登录，回到工具点 **「保存当前」**
4. 之后在列表里选中目标账号，点 **「切换并重启」** 即可

> 昵称如果显示成 UID 片段，是因为登录态里的昵称被应用加密了。右键 →「重命名」给它起个好认的名字。

### 安全提示

切换会**关闭 WorkBuddy**，正在进行的对话会被中断。工具在执行前会弹确认框；不想被打断时用「仅写入」模式。

### 遇到问题先点「自愈修复」

它会检查三件事并自动修复：
1. 账号存储目录的联接是否完好
2. 本地会话是否被账号隔离（共享模式下所有账号能看到同一份列表）
3. 各账号的会话列表快照是否一致

日志写在 `~/.wb-switch/wb-switch-app.log`。

---

## 工作原理

### 账号存储

WorkBuddy 的登录态是一个 JSON 文件：

| 平台 | 文件 |
|---|---|
| 国内版 | `<配置目录>\auth\workbuddy-desktop.info` |
| 海外版 | `<配置目录>\auth\workbuddy-desktop-ai.info` |

配置目录默认 `~/.workbuddy`，旧版本位于 `%LOCALAPPDATA%\CodeBuddyExtension\Data\Public\auth`。文件中包含账号信息（`account`）、令牌（`auth.accessToken` / `refreshToken`）以及账号列表。

### 切换时序

```
点击切换
  └─ 校验 / 修复目录联接
  └─ 关闭 WorkBuddy（必须先关：运行中的应用会把内存态回写文件，覆盖写入结果）
  └─ 备份当前账号文件
  └─ 原子写入目标账号（临时文件 + os.replace）
  └─ 读回校验 uid 与目标一致
  └─ 启动对应平台的客户端
```

### 目录联接

`~/.workbuddy/auth` 与旧路径 `.../CodeBuddyExtension/Data/Public/auth` 都是指向 `~/.workbuddy/auth-unified` 的 junction。这样无论工具写哪条路径、应用读哪条路径，落在同一个物理目录，不存在"写了一个、读了另一个"的问题。

### 会话共享

WorkBuddy 查询本地会话的可见性条件是：

```sql
WHERE transport='local' AND (user_id = 当前账号 OR user_id = '')
```

`user_id` 为空串的会话**对所有账号可见**。自愈功能会把本地会话的 `user_id` 清空，实现「所有账号共用一份会话列表」。云端同步的会话（`transport='cloud'`）不受影响。

---

## 数据与隐私

- **纯本地运行，无任何网络请求。**
- 账号库：`~/.wb-switch/accounts.json`，内含未加密的 access/refresh token。
  **这个文件等价于你的登录凭据，不要提交到仓库、不要发给别人。**
- 备份：`~/.wb-switch/backups/`（每次切换/自愈前的自动备份）。
- 卸载会删除程序与快捷方式，但**保留** `~/.wb-switch`，以免丢失账号列表。要彻底清除请手动删除该目录。

---

## 常见问题

**Q：点了切换，重开后还是原账号？**
A：确认切换时工具确实关闭了 WorkBuddy（可能被其他程序拉起）。先点「自愈修复」，再试一次。另外检查 `~/.wb-switch/wb-switch-app.log` 里的切换记录。

**Q：提示「未找到启动程序」？**
A：工具会从运行中进程、`~/.wb-switch/workbuddy_exe.json`、注册表、常见安装路径依次查找。都找不到时请手动打开 WorkBuddy，账号文件已经写好了，打开即为目标账号。

**Q：切到别的账号后会话列表空了？**
A：点「自愈修复」。会话共享依赖上面那条 SQL 条件，自愈会把本地会话的归属清空。

**Q：能用多个账号同时在线吗？**
A：不能。WorkBuddy 的启动器用全局互斥量做单实例限制，同一份安装无法多开。切换仍是"注销换人"的机制，只是自动化了。

**Q：支持 macOS / Linux 吗？**
A：目前只支持 Windows（依赖 junction、注册表、Win32 进程接口）。

---

## 项目结构

```
workbuddy-switch/
├─ src/
│  ├─ app.py            # 主入口（正常启动 / --uninstall / --heal）
│  ├─ core.py           # 路径解析、进程控制、junction、切换、自愈
│  ├─ gui.py            # PySide6 主界面
│  ├─ setup_gui.py      # 安装向导
│  ├─ installer.py      # 安装 / 卸载实现
│  ├─ shortcut.py       # 创建 .lnk（ctypes 调 COM IShellLink）
│  └─ assets/           # 图标
├─ tools/
│  ├─ gen_icon.py       # 生成图标
│  └─ gen_screenshot.py # 生成 README 截图（虚构数据）
├─ build.py             # PyInstaller 打包
└─ docs/
```

调试用命令行：

```bash
WorkBuddySwitch.exe --heal       # 静默跑一次自愈
WorkBuddySwitch.exe --version    # 版本号
WorkBuddySwitch.exe --uninstall  # 卸载
```

---

## 免责声明

本项目为个人效率工具，与 WorkBuddy 官方无关。它会直接读写应用的本地账号文件与数据库，请自行评估风险。使用前建议确认 `~/.wb-switch/backups/` 中存在可用备份。

## License

[MIT](LICENSE)
