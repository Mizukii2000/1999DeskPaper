# 1999DeskPaper v1.5.2

Windows 互动壁纸工具。支持本地壁纸、角色动画、点击语音和跟随所选程序的音量驱动口型。

## 覆盖更新

从托盘退出程序，备份原目录和 %LOCALAPPDATA%\1999Desk。将 1999DeskPaper-v1.5.2-update.zip 解压到原 launch.bat 所在目录，选择替换同名文件，再双击 launch.bat。所有旧版本均可直接覆盖更新，无需逐版安装。请勿运行旧版卸载脚本。

## 安装和启动

1. 新用户下载 `1999DeskPaper-v1.5.0.zip`，解压到文档等可写目录，再按上面的步骤覆盖更新到 v1.5.2。
2. 双击 `launch.bat`。第一次可能弹出「打开文件 - 安全警告」（提示无法验证发布者），点「运行」即可——程序会顺手清除这些文件的「来自网络」标记，之后不再提示。首次会联网安装依赖。缺少 Python 时，按提示输入 `Y`，由 Windows 包管理器安装。

启动后，从右上角打开「壁纸」或「人物」。第一次启动时，程序会自动下载角色渲染运行库（下表的四个脚本，约 1.4 MB），随后弹出「选择你的第一个角色」，从网站列表中挑一个即可开始下载。

之后可随时在「人物」面板里更换角色。
## 绑定壁纸与自动轮换

- 在「人物」中右键本地人物，选择「绑定壁纸」。点击造型旁的调整按钮，选择壁纸并保存。点击「预览」可临时查看组合，退出面板后恢复原桌面。
- 在「人物管理 → 自动轮换」中选择本地人物，点击「剔除造型」。默认全部勾选，取消勾选的造型会跳过自动轮换，仍可手动切换。先保存造型列表，再回到自动轮换面板，打开「开启轮换」并保存。
- 「每次开机」会在关机或重启时保存下一套造型和绑定壁纸。若程序已退出，则在下次开机首次启动时补选。
- 「每次开启显示器」会在电脑进入睡眠或休眠时提前切换，唤醒后不会再切一次。此选项也包含开机轮换，单独开关显示器不会触发。
- 「每次从全屏切回桌面」会在前台窗口进入全屏或最大化时提前切换，回到桌面即可看到新造型。
- 「按时间轮换」默认 10 分钟，可自定义整数分钟，最短 1 分钟。所有自动轮换共用 10 秒冷却。
- 每次从勾选的本地可用造型中随机选择一套，跳过当前造型。可用造型达到 7 套时，最近 5 次轮换的造型不会重复。可用造型为 3～6 套时，每轮随机抽完再重新打乱。仅有 2 套时交替显示。有绑定时同步切换主屏壁纸，未绑定或文件失效时沿用当前壁纸。

## 角色运行库

程序首次启动时自动从各项目的官方 CDN 下载下列文件到 `assets/characters/l2d/`，下载过程中会显示进度条。若网络不可用，也可以手动放置，放好后重启 1999Desk。

已存在的文件会跳过，只补缺失的部分。

| 文件位置 | 来源 |
| -------- | --- |
| `assets/characters/l2d/cubism/core.js` | [Live2D Cubism SDK for Web](https://www.live2d.com/en/sdk/download/web/) 自带的 Core 浏览器脚本 |
| `assets/characters/l2d/cubism/pixi.js` | [PixiJS v6.5.10](https://github.com/pixijs/pixijs/releases/tag/v6.5.10) 浏览器构建 |
| `assets/characters/l2d/cubism/display.js` | [pixi-live2d-display](https://github.com/guansss/pixi-live2d-display) 的 Cubism 4 浏览器构建，须提供 `PIXI.live2d.Live2DModel` |
| `assets/characters/l2d/spine-player.js` | [Spine Web Player](https://esotericsoftware.com/spine-player)，版本须匹配所用 Spine 模型 |

## 卸载

在托盘图标上右键退出 1999Desk，然后删除解压目录即可，其中包含程序、虚拟环境和已下载的素材。

用户设置和缓存位于 `%LOCALAPPDATA%\1999Desk`，需要一并清除时手动删除该目录。

## 公开仓库包含什么

公开仓库提交程序源码、安装脚本、依赖清单、说明、程序图标、默认壁纸和语音情绪表。`.gitignore` 会排除第三方运行库、模型、贴图、语音、其他壁纸、字体和资源缓存。发布前用 `git status --short` 检查待提交文件，已有 Git 历史时也要检查已跟踪文件与历史对象。源码和第三方素材说明见 [原项目许可说明](assets/license.txt)。

游戏素材和第三方脚本有各自的权利人和条款。Live2D Core 与 Spine 的运行和分发条件分别见 [Live2D 官方 Core 说明](https://docs.live2d.com/en/cubism-sdk-manual/cubism-core/) 和 [Spine Editor 及 Runtimes 许可](https://esotericsoftware.com/spine-editor-license)。

## 插件

从发布页单独下载 `1999DeskPaper-music-plugin-v1.1.2.zip`，在「设置 → 插件」导入后打开音乐播放器开关。其他插件也通过同一入口导入并启用。再次导入同一作者、同一 ID 的更高版本可更新。插件保存在项目的 plugins 目录，更新主程序时请保留此目录。如需临时跳过插件，请退出后执行 `launch.bat --safe-mode`。格式与限制见 [Plugin 开发指南](Plugin开发指南.md)。

## 界面字体

安装资源包含 [PT Serif 常规体](https://github.com/google/fonts/tree/main/ofl/ptserif)，由 ParaType 提供。授权文件见 `assets/fonts/PTSerif-OFL.txt`。
