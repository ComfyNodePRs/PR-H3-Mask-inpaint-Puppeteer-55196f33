# ComfyUI H3 Mask inpaint Puppeteer

**English** · [Русский](README.ru.md) · [简体中文](README.zh-CN.md)

**A video mask editor built for MiniMax H3 in ComfyUI.** Animate regions in a clip and prepare it for H3 at 24 FPS with compatible dimensions and length.

- **MiniMax H3 Fun ControlNet** — use `mask_video` for one combined inpainting mask, even when you draw several shapes.
- **MiniMax H3 Reference to Video** — use `reference_video` for a clip with independently moving color markers. Refer to the colors in your prompt, for example “Replace the red square with a car.”
- **Two nodes in one package** — **H3 Mask inpaint Puppeteer** prepares the clip and its masks, **H3 Part Splitter** cuts that clip into H3-valid parts, so a scene can run longer than a single generation.

![H3 Mask inpaint Puppeteer editor with three colored masks on a video frame](media/h3-mask-puppeteer.jpg)

[Watch the node’s output example (MP4)](media/h3-example.mp4)

![Two-stage inpaint example made with both nodes (MP4 poster)](media/h3-inpaint-splitter-example.jpg)

[Watch the two-stage inpaint + split example (MP4)](media/h3-inpaint-splitter-example.mp4) · [Example workflow (JSON)](examples/Example-H3-Mask-inpaint-Puppeteer-H3-Part-Splitter.json)

## Installation from GitHub

Run this command from `ComfyUI/custom_nodes`, then restart ComfyUI:

```bash
git clone https://github.com/Konstantin-Raw-Fantasy/H3-Mask-inpaint-Puppeteer.git
```

**ComfyUI Manager** installation is planned once the node is listed in Comfy Registry. Use GitHub for now.

## Quick start

1. Add **H3 Mask inpaint Puppeteer**, upload a clip, press **Run**, then open **Launch Mask Editor**.
2. Press **Add mask**, choose a color, and click the video to place it.
3. **Play** — click the mask once and move the mouse without holding the button. Click again to release. **Start Manual** — choose a frame, hold the left button to drag the mask, then release.
4. Use **Preview** to check the movement, then **Save mask & return** and press **Run** again.

**Mouse wheel** — scroll down to shrink the mask and suggest movement away from the viewer, or up to enlarge it and suggest movement toward the viewer.

## Longer scenes with H3 Part Splitter

Add **H3 Part Splitter** and connect the violet **split** output of the Puppeteer into it. Set **Duration (s)** to the length of this part; **0** takes what is left. Connect the **split** output of this node into the next splitter to continue the scene.

Set **context_length** to the frames your extend node pins at the start of this part, and put the same number into that node — the first stage of a scene uses **0**. The splitter also outputs this number, so you can wire it instead of typing it. After a run the node label shows the real length of the part.

## Connection examples

**Fun ControlNet** — connect `mask_video` to `mask` and `source_video` to `source_video`. All shapes share one inpainting mask.

![H3 Mask inpaint Puppeteer connected to Apply MiniMax H3 Fun ControlNet](media/h3-controlnet-connection.png)

**Reference to Video** — connect `reference_video` to `ref_video_0` and match `width`, `height`, and `length` using the Puppeteer outputs. Refer to the colored markers in the prompt for `<Video 1>`.

![H3 Mask inpaint Puppeteer connected to MiniMax H3 Reference to Video](media/h3-reference-connection.png)

## Requirements

Use a ComfyUI build with native MiniMax H3 nodes and video loading. No extra Python packages or VHS are required for the editor. To generate or edit video, you still need the appropriate MiniMax H3 model files.

## License

[MIT](LICENSE). Fork of [BISAM20/ComfyUI-AnimatedMaskEditor](https://github.com/BISAM20/ComfyUI-AnimatedMaskEditor), with the original attribution preserved.
