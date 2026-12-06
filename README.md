# ComfyUI-H3-MaskPuppeteer v0.2.3

A standalone MIT fork of [BISAM20/ComfyUI-AnimatedMaskEditor](https://github.com/BISAM20/ComfyUI-AnimatedMaskEditor), based on the installed source at commit `c4827735837ad4c1f5eb542b54f8cb40d76906c6`. The original copyright and MIT license are preserved. The node ID, editor routes and backup directory are separate from the original's.

## Windows portable installation

1. Copy the entire `ComfyUI-H3-MaskPuppeteer` folder next to, not over, `ComfyUI-AnimatedMaskEditor` in `ComfyUI/custom_nodes`. The fork must be one directory deep.
2. Restart ComfyUI, reload its browser page and add **H3 Mask Puppeteer**. The fork needs no extra Python libraries beyond ComfyUI's own dependencies.

If you run more than one ComfyUI instance, restart the one you actually use. A browser refresh alone does not reload the Python node. An older server may reject a newer workflow's `reference_video` connection with `tuple index out of range`.

## Prepare and animate

- To work without VHS, press **choose video to upload** or choose an existing `video_file` from ComfyUI's input folder. The original clip is previewed inside the node before Queue. For a codec the browser cannot play, the node shows the first frame if decodable. This requires a ComfyUI version with native video support. The workflow saves the filename, not the video itself.
- Alternatively, connect VHS **IMAGE** to the optional `video` input, VHS **VHS_VIDEOINFO** to `video_info` for frame rate, and VHS **AUDIO** to `audio` if needed. A connected IMAGE takes priority over the file. A bare IMAGE without metadata is treated as 24 FPS.
- Set **Trim start (s)** and **Trim end (s)** as whole seconds from the start of the source. The end is exclusive, and **-1** means the end of the clip. With **Size by → Width x Height**, enter dimensions (**-1** uses the source) and choose crop, pad or stretch. Older workflows with 0 in these three fields still work. Dimensions round up to multiples of 32. With **Megapixels**, only **Scale to MP** applies to sizing. The node preserves the clip's aspect ratio, rounds to the nearest H3 canvas and pads if necessary. The final pixel area is approximate after rounding. Both modes use 24 FPS and cut the clip back to the last `17n+5` frame count that fits inside the trim, so the output length is always valid for MiniMax H3 and the last output frame is always a real source frame. A 10 second trim at 24 FPS becomes 226 frames (9.417 s); the dropped tail is at most 16 frames.
- Set preparation controls **before** drawing. Requeue and reopen the editor after changing them. Existing tracks are not retimed when preparation changes. On old saved workflows, frame trims with an explicit old source FPS are approximated as whole seconds. Otherwise re-enter the trim as seconds.
- Run the workflow once, then open the editor. It starts in **Fit & Center**, with **Square** selected when there are no masks. After drawing, click an existing mask or pick it from **Shapes** to edit it. For frame-by-frame work, press **Start Manual**, choose a frame, drag the mask with the left button held and release to record the position. For automatic playback, set speed and countdown, then press **Play** below the canvas. Click the mask once, move without holding the button, and click again to release. **Preview** plays without recording. The wheel resizes the selected or grabbed mask. Use the canvas buttons to zoom the video.
- In the left panel, **Raw** uses the recorded movement as-is and **Smooth** reduces small jumps without replacing the original take. **Reset** clears the mask's motion and later keyframes, keeps its shape and returns to the first frame.
- Use **Add mask** for each new region. Pick a color, then click on the video to place the mask. The first proposed color is red; later masks are offered different colors. Select a shape to change **Mask color** without affecting the others. Shapes start at 100% opacity. Save in the editor and look for **Mask saved** on the graph node. Save the ComfyUI workflow to keep it. Queue again to render the saved masks.
- If an outline of the old object leaks through, raise **Mask Grow (px)** above 0. It expands the white region by a circular radius in prepared-frame pixels, including after inversion, without blurring the boundary. It affects the output mask and overlays, not the raw upload preview. Earlier Feather values are not reused as growth.

## Outputs and MiniMax H3

`mask_sequence` is a MASK batch. `source_video` is the prepared clean IMAGE batch. `overlay_preview` shows the chosen color over the masked region, and `masked_video` renders that region white. All are on the same timeline. The remaining outputs are `output_width`, `output_height`, `length` (in frames), `fps` and `audio`. The latter carries the source audio clipped to the same frame interval as the video, so audio and video always end on the same frame, or no signal when the source has no audio.

**Fun ControlNet** accepts one `MASK`. Connect `mask_sequence` for all drawn regions as one mask and `source_video` for clean footage. White (1) is the region to regenerate.

**MiniMax H3 Reference to Video** accepts reference frames, not MASK inputs. For several prompt-directed edits, connect `reference_video` to its first `ref_video` input. Each moving shape appears as a color in the same clip. Connect `output_width`, `output_height` and `length` to the corresponding controls, and supply the video VAE for reference latents. Example prompt: “In <Video 1>, replace the red square with a car and the blue square with a person. Keep the camera and unmarked regions unchanged.” This is reference conditioning, not a hard mask guarantee. The colored reference ignores ControlNet mask inversion and growth.

A safe starting geometry is 1344×768 or 768×1344, for example 124 frames at 24 FPS. See the [native source](https://github.com/Comfy-Org/ComfyUI/blob/master/comfy_extras/nodes_minimax_h3.py) and [Reference to Video documentation](https://docs.comfy.org/built-in-nodes/MiniMaxH3ReferenceToVideo). No example workflow is supplied until a model run verifies it.

## Tests and memory

Run `python -B test_puppeteer.py` with ComfyUI's Python and `node test_motion.cjs`. They cover low-resolution 500/1000-frame rendering and simplification, H3 snapping, VHS FPS, trim, resizing, route isolation and backup. They do not measure browser interactions or full-resolution VRAM/RAM use. The browser keeps up to 12 decoded JPEGs and the node resizes in chunks. Full output batches are materialized for ComfyUI. Three RGB float32 batches and a mask at 1344×768 cost about 4.8 GiB for 124 frames, before input and caches. Start with a short clip at low resolution for the first UI check.

## Release steps

1. Smoke-test original and fork in the same live ComfyUI. Test VHS queue, editor launch, countdown/capture, stepping, save/reopen, then run one real H3 inpaint. Save a verified workflow only after that succeeds.
2. Sign in to GitHub and create a public repository named **ComfyUI-H3-MaskPuppeteer** under your account, preferably as a fork if you want GitHub's fork relationship. Add its actual URL as `Repository` under `[project.urls]`. Commit the source and retained MIT license, push, tag `v0.2.3` and create the release.
3. Sign in to [Comfy Registry](https://registry.comfy.org/), create/select your own publisher, set its ID in `pyproject.toml`, and create a publishing key. Update the metadata before tagging the final release.
4. With Comfy CLI installed, run `comfy node publish` from the tracked repository and enter the key at its hidden prompt. Do not commit the key or paste it into chat. Confirm the returned Registry page lists version 0.2.3, then verify install from ComfyUI Manager. See the [official publishing instructions](https://docs.comfy.org/registry/publishing).
