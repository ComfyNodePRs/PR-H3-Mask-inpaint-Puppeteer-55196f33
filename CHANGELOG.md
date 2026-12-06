# Changelog

## 0.2.4

- Renamed the `mask_sequence` output to **`mask_video`** on both H3 Mask inpaint Puppeteer and H3 Part Splitter (and inside the `split` bundle). The slot positions did not change, so saved graphs keep their wires; only the label people read changed.
- Fixed: **Mask opacity** in the editor is now a view aid only. Before, the percentage was baked into the generated mask, so a shape at 50% produced mask values of 0.5 and the inpaint model was told that only half of the area could change. The mask is now fully solid wherever a shape covers it, at any opacity and for every shape type; the fade stays inside the editor canvas so you can still see the picture under the shape while you paint. Per-frame opacity keyframes keep working for that on-screen fade. The slider label says `(view only)`.
- Renamed the node to **H3 Mask inpaint Puppeteer** (the internal name `H3MaskPuppeteer` is unchanged, saved workflows keep working).
- Removed the `mask_grow` and `invert` widgets. The mask now leaves the node exactly as drawn; use the core **GrowMask** and **InvertMask** nodes after it. Saved graphs load with those two stored values dropped automatically.
- Added the `split` output: the whole prepared clip (video, mask, reference, audio) as one violet bundle wire.
- Added **H3 Part Splitter**: chain the `split` wire through identical splitter nodes, enter whole seconds per part (`0` = everything that is left), and each node cuts its own part on the `17n+5` H3 frame grid, floored so no part ever asks for frames that do not exist. Audio is cut on the matching sample boundaries. After a run the node shows only whole seconds: this part and what is left for the next one.
- The splitter understands extend stages: `context_length` is the frames the extend node pins at this part's head and trims back afterwards, so the plate is `seconds*fps + context_length` floored once to the grid and the part still delivers the requested useful seconds. It is a single INT field with a socket, named and typed exactly like H3 Join Match's `context_length`, so the two stay wireable without conversion, and the widget stays editable. Default is `0` = no extend node; the first stage has nothing to pin, so its head is 0 whatever the field says. Valid values are 5, 22, 39, 56, 73, 90, 107, 124 (the lengths H3 can pin); the field takes any INT, and a number between those values is snapped down to the smaller one, exactly like H3 Motion Context snaps its own `context_length`. The field also keeps its connection dot visible while nothing is wired (the frontend hides a widget's socket until hover or connection), so it is obvious the field accepts a wire.
- Added the `context_length` INT output on the splitter: the frames the stage actually pins, after clamping to the previous part and snapping to a valid value. Wire it into the extend node's `context_length` (H3 Join Match, and any future node with such an INT input) so the two numbers cannot drift apart. It is the LAST output slot, so already wired graphs keep every existing link. The wire goes forward only: taking the number back from a stage's own extend node into that stage's splitter closes a dependency cycle, which is why the tooltip no longer suggests it. Video/mask/reference outputs carry the pinned head (for the sampler), the audio output carries only the useful window, so concatenated sound matches the concatenated final video.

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
