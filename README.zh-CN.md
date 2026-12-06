# ComfyUI H3 Mask inpaint Puppeteer

[English](README.md) · [Русский](README.ru.md) · **简体中文**

**专为 ComfyUI 中的 MiniMax H3 设计的视频遮罩编辑器。** 可录制遮罩运动轨迹，并自动将视频处理为 24 FPS，匹配 H3 所需的分辨率和帧数。

- **MiniMax H3 Fun ControlNet**：使用 `mask_video`，将绘制的多个区域合并为一份局部重绘遮罩。
- **MiniMax H3 Reference to Video**：使用 `reference_video`，获得带有独立运动的彩色标记的视频。在提示词中指明颜色，例如“把红色方块替换成一辆汽车”。
- **一个套件包含两个节点**：**H3 Mask inpaint Puppeteer** 处理视频和遮罩，**H3 Part Splitter** 把处理好的视频切成 H3 可用的片段，让场景长度超过一次生成。

![H3 Mask inpaint Puppeteer 编辑器在视频画面上显示三块彩色遮罩](media/h3-mask-puppeteer.jpg)

[观看节点输出示例（MP4）](media/h3-example.mp4)

![用两个节点制作的两段式局部重绘示例（MP4 封面）](media/h3-inpaint-splitter-example.jpg)

[观看两段式局部重绘与切分示例（MP4）](media/h3-inpaint-splitter-example.mp4) · [示例工作流（JSON）](examples/Example-H3-Mask-inpaint-Puppeteer-H3-Part-Splitter.json)

## 从 GitHub 安装

在 `ComfyUI/custom_nodes` 目录中运行以下命令，然后重启 ComfyUI：

```bash
git clone https://github.com/Konstantin-Raw-Fantasy/H3-Mask-inpaint-Puppeteer.git
```

节点在 Comfy Registry 上架后，即可通过 **ComfyUI Manager** 安装。目前请从 GitHub 安装。

## 快速上手

1. 添加 **H3 Mask inpaint Puppeteer** 节点，上传视频，点击 **Run**，再点击 **Launch Mask Editor**。
2. 点击 **Add mask**，选择颜色，然后在视频画面上单击放置遮罩。
3. **Play**：用鼠标左键单击遮罩后，无需按住鼠标即可移动，再单击一次松开遮罩。**Start Manual**：选定一帧，按住鼠标左键拖动遮罩。
4. 用 **Preview** 检查运动效果，点击 **Save mask & return**，返回 ComfyUI 后再次点击 **Run**。

**鼠标滚轮**：向下滚动可缩小遮罩，表现远离观众；向上滚动可扩大遮罩，表现靠近观众。

## 更长的场景：H3 Part Splitter

添加 **H3 Part Splitter** 节点，并把 Puppeteer 的紫色 **split** 输出接到它。在 **Duration (s)** 中填写本段时长，填 **0** 表示取剩余部分。要继续场景，就把本节点的 **split** 输出接到下一个切分节点。

在 **context_length** 中填写扩展节点在本段开头固定的帧数，并在该扩展节点中填入同一个数值；场景的第一段使用 **0**。切分节点也会输出这个数值，因此可以直接接线而不必手填。运行一次后，节点标题会显示本段的实际长度。

## 接线示例

**Fun ControlNet** — 将 `mask_video` 接到 `mask`，将 `source_video` 接到 `source_video`。所有图形会合并为一份局部重绘遮罩。

![H3 Mask inpaint Puppeteer 连接到 Apply MiniMax H3 Fun ControlNet](media/h3-controlnet-connection.png)

**Reference to Video** — 将 `reference_video` 接到 `ref_video_0`，并用 Puppeteer 的输出设置宽度、高度和帧数。在提示词中指明 `<Video 1>` 里的彩色标记。

![H3 Mask inpaint Puppeteer 连接到 MiniMax H3 Reference to Video](media/h3-reference-connection.png)

## 环境要求

需要支持 MiniMax H3 原生节点和视频加载的 ComfyUI 版本。编辑器无需额外的 Python 依赖，也不需要 VHS。生成或编辑视频仍需对应的 MiniMax H3 模型文件。

## 许可证

[MIT](LICENSE)。本项目是 [BISAM20/ComfyUI-AnimatedMaskEditor](https://github.com/BISAM20/ComfyUI-AnimatedMaskEditor) 的分支，保留原作者署名。
