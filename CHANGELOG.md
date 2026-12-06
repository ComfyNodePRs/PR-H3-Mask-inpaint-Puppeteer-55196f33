# Changelog

## 0.2.3

- Trim end now cuts back to the last `17n+5` frame count that fits inside the trim instead of extending past it. The output never ends on a duplicated last frame: every output frame is a real source frame, the audio ends on the same frame as the video, and the length is always valid for MiniMax H3. A 10 second trim at 24 FPS yields 226 frames (9.417 s) instead of 243 with 3 held frames.

## 0.2.2

- Made Save mask & return a clearly marked, fixed action below the scrolling timeline, with the next step shown below it.

## 0.2.1

- Simplified editor buttons and mask rows, and moved recording status below the frame slider. No changes to the node or recording logic.

## 0.2.0

- Made `-1` the default trim end and source-size sentinel. Older `0` values still work.
- Removed the separate Select/Move tool, rotation controls, Stencil Mode and redundant opacity-keyframe button. Old rotations and stencil settings still render.
- Matched the Manual and Play buttons and made Reset pastel red.

## 0.1.9

- Added exclusive Width x Height and Megapixels sizing modes. Megapixels use the source aspect ratio and pad to the nearest H3 canvas.
- Add mask opens the color picker immediately and shows where to click to place the new mask.

## 0.1.8

- Only restores new output sockets that are registered in the current ComfyUI server.
- Fixed the cache hook signature so the server can pass its full set of node inputs.

## 0.1.7

- Renamed the existing frame-count output to `length`, retaining its connection slot.
- Simplified the side panels and removed the blinking keyframe indicator, legend, and outline toggle.
- Manual uses hold-and-drag per frame. Play uses single-click capture during playback.
- The wheel now resizes masks. Video zoom is available only through the canvas buttons.

## 0.1.6

- Added per-shape colors and an Add mask shortcut for separate moving regions.
- Added `reference_video`, a color-marked IMAGE batch for MiniMax H3 Reference to Video. Fun ControlNet still uses the existing single combined MASK batch.

## 0.1.5

- Restored the frame scrubber, Play and Reset below the canvas and added read-only Preview.
- Added a saved mask color and full opacity by default. The color changes the previews, not the H3 mask.
- Added a saved-mask indicator to the graph node and clearer separation of the two editor control panels.

## 0.1.4

- Made Fit & Center and the Square tool the editor defaults.
- Split the controls into Manual frame select and Play all frames. Added 0.1× playback and Reset.
- Replaced the motion edit buttons with a Raw/Smooth setting. Reset clears animation, not the shapes.

## 0.1.3

- Made the node H3-only. It trims in whole seconds and automatically aligns resolution, frame rate and duration.
- Added audio output synchronized to the aligned timeline and optional external audio for IMAGE batches.
- Moved the motion controls into the timeline panel and unified Play with the countdown and click-to-capture recording. Playback stops at the last frame.
- Added a full-width green editor button and migration for earlier saved widget layouts.

## 0.1.2

- Replaced Feather with Mask Grow (px), a hard-edged expansion by radius on the prepared canvas.
- Removed the fork's SciPy requirement. Workflows saved with the old Feather widget start with Mask Grow set to 0.
- Added a dedicated `choose video to upload` button with an inline, playable source preview before Queue. A first-frame still is shown if the browser cannot play the clip.

## 0.1.1

- Added native ComfyUI video upload and file selection directly in H3 Mask Puppeteer, with source FPS read from the file.
- Kept the optional IMAGE and VHS_VIDEOINFO inputs. A connected IMAGE takes priority.
- Reuses the prepared file frames on mask-only edits while the video file and preparation controls remain unchanged.

## 0.1.0

- Forked AnimatedMaskEditor with a separate node identity, editor route and backup directory.
- Added VHS metadata, inclusive trimming, FPS conversion, canvas sizing and MiniMax H3 alignment.
- Added click-to-capture Auto and Manual recording, pointer offset, scale and continuous rotation, take history, path preview and non-destructive track processing.
- Added prepared clean video, diagnostic overlay and white-masked video, plus output dimensions, runtime frame count and FPS.
- Added bounded editor caching, chunked resizing and synthetic long-sequence tests.
