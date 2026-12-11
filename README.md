# 1999Desk

Windows 互动壁纸工具。支持本地壁纸、角色动画、点击语音和跟随所选程序的音量驱动口型。

## 安装和启动

1. 安装 Windows 版 64 位 Python 3.13，安装时勾选 **Add Python to PATH**。
2. 将仓库解压到当前用户可写的目录，例如文档文件夹。
3. 双击 `setup.bat`。脚本会在项目内创建 `.venv` 并安装依赖。
4. 双击 `launch.bat`。在命令行运行 `launch.bat --preview` 可使用普通窗口预览。
5. 从右上角打开「壁纸」或「人物」。本地壁纸可通过壁纸面板导入，在线目录需要网络。人物下载后，可在 L2D 抽屉切换造型，在「人物 → 本地资源」右键删除普通已下载角色。

纯源码安装首次启动会显示纯色背景；未安装模型时会显示提示。壁纸下载保存到 `assets/backgrounds`，角色素材保存到 `assets/characters`，个人设置写入 `%LOCALAPPDATA%/1999Desk`。

## 可选角色运行库

从各项目的官方渠道获取与你的模型兼容的版本，并遵循其使用和发布条款。放好文件后重启 1999Desk。

| 文件位置 | 来源 |
| --- | --- |
| `assets/characters/l2d/cubism/core.js` | [Live2D Cubism SDK for Web](https://www.live2d.com/en/sdk/download/web/) 自带的 Core 浏览器脚本 |
| `assets/characters/l2d/cubism/pixi.js` | [PixiJS v6.5.10](https://github.com/pixijs/pixijs/releases/tag/v6.5.10) 浏览器构建 |
| `assets/characters/l2d/cubism/display.js` | [pixi-live2d-display](https://github.com/guansss/pixi-live2d-display) 的 Cubism 4 浏览器构建，须提供 `PIXI.live2d.Live2DModel` |
| `assets/characters/l2d/spine-player.js` | [Spine Web Player](https://esotericsoftware.com/spine-player)，版本须匹配所用 Spine 模型 |

## 公开仓库包含什么

公开仓库提交程序源码、安装脚本、依赖清单和说明。`.gitignore` 会排除第三方运行库、模型、贴图、语音、壁纸、图标、字体和资源缓存。发布前用 `git status --short` 检查待提交文件，已有 Git 历史时也要检查已跟踪文件与历史对象。源码和第三方素材说明见 [原项目许可说明](assets/license.txt)。

游戏素材和第三方脚本有各自的权利人和条款。当前发布清单排除这些文件。Live2D Core 与 Spine 的运行和分发条件分别见 [Live2D 官方 Core 说明](https://docs.live2d.com/en/cubism-sdk-manual/cubism-core/) 和 [Spine Editor 及 Runtimes 许可](https://esotericsoftware.com/spine-editor-license)。
