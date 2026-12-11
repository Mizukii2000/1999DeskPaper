# 1999Desk

Windows 互动壁纸工具。支持本地壁纸、角色动画、点击语音和跟随所选程序的音量驱动口型。

## 安装和启动

1. 解压zip文件到文档等可写目录。
2. 如果双击 `launch.bat` 时弹出「打开文件 - 安全警告」（提示无法验证发布者），先双击同目录下的 `解除锁定.bat` 运行一次，再启动即可不再提示。
3. 双击 `launch.bat`。首次会联网安装依赖。缺少 Python 时，按提示输入 `Y`，由 Windows 包管理器安装。

启动后，从右上角打开「壁纸」或「人物」。第一次启动时，程序会自动下载角色渲染运行库（下表的四个脚本，约 1.4 MB），随后弹出「选择你的第一个角色」，从网站列表中挑一个即可开始下载。

之后可随时在「人物」面板里更换角色。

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

双击 `uninstall.bat`。会打开一个确认窗口，说明将关闭正在运行的 1999Desk 并清除本副本的开机启动项；需要的话可勾选「同时删除用户设置和缓存」（默认不勾，保留）。点「卸载」后显示进度条，逐项显示关闭程序、清除启动项、删除数据的进度，完成后关闭窗口即可。

需要完全移除时，再删除解压目录，其中包含程序、虚拟环境和已下载的素材。

## 公开仓库包含什么

公开仓库提交程序源码、安装脚本、依赖清单、说明和程序图标。`.gitignore` 会排除第三方运行库、模型、贴图、语音、壁纸、字体和资源缓存。发布前用 `git status --short` 检查待提交文件，已有 Git 历史时也要检查已跟踪文件与历史对象。源码和第三方素材说明见 [原项目许可说明](assets/license.txt)。

游戏素材和第三方脚本有各自的权利人和条款。当前发布清单排除这些文件。Live2D Core 与 Spine 的运行和分发条件分别见 [Live2D 官方 Core 说明](https://docs.live2d.com/en/cubism-sdk-manual/cubism-core/) 和 [Spine Editor 及 Runtimes 许可](https://esotericsoftware.com/spine-editor-license)。

