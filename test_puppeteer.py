import importlib.util
import json
from pathlib import Path
import tempfile
import types
import sys
import unittest
from unittest.mock import patch

import numpy as np
import torch
from aiohttp import web

ROOT = Path(__file__).parent
tmp = tempfile.TemporaryDirectory()
routes = web.RouteTableDef()
sys.modules["server"] = types.SimpleNamespace(PromptServer=types.SimpleNamespace(instance=types.SimpleNamespace(routes=routes)))
input_dir = Path(tmp.name) / "input"
input_dir.mkdir()
sys.modules["folder_paths"] = types.SimpleNamespace(
    get_user_directory=lambda: tmp.name, get_input_directory=lambda: str(input_dir),
    filter_files_content_types=lambda names, types: [n for n in names if n.endswith(".mp4")],
)
spec = importlib.util.spec_from_file_location("puppeteer", ROOT / "__init__.py",
                                               submodule_search_locations=[str(ROOT)])
pkg = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = pkg
spec.loader.exec_module(pkg)
from puppeteer.pipeline import dimensions_for_mp, grow_mask, prepare, prepare_h3, snap
from puppeteer.animated_mask_node import H3MaskPuppeteer, save_backup, load_backup
from puppeteer.h3_split import H3PartSplitter, make_clip, _snap_pin
from puppeteer.video_file import input_path, video_files


class Tests(unittest.TestCase):
    def test_auto_size_and_end_defaults_accept_old_zero_aliases(self):
        x=torch.ones((5,32,64,3))
        y,_,_=prepare_h3(x,0,-1,-1,-1,"crop")
        previous,_,_=prepare_h3(x,0,0,0,0,"crop")
        self.assertTrue(torch.equal(y,previous))
        schema=H3MaskPuppeteer.INPUT_TYPES()
        self.assertEqual(schema["required"]["trim_end_seconds"][1]["default"],-1)
        for dim in ("output_width","output_height"):
            self.assertEqual(schema["optional"][dim][1]["default"],-1)
    def test_mp_size_preserves_aspect_and_excludes_manual_dimensions(self):
        self.assertEqual(dimensions_for_mp(1920,1080,1.0),(1344,736))
        self.assertEqual(dimensions_for_mp(1080,1920,1.0),(736,1344))
        self.assertNotEqual(dimensions_for_mp(1920,1080,1.0),dimensions_for_mp(1920,1080,1.1))
        x=torch.ones((1,18,32,3))
        y,_,_=prepare_h3(x,0,0,64,64,"stretch",size_mode="Megapixels",scale_to_mp=.1)
        w,h=dimensions_for_mp(32,18,.1)
        self.assertEqual(y.shape,(5,h,w,3))
        self.assertEqual(y[0,h//2,w//2].tolist(),[1,1,1])
        self.assertEqual(y[0,h//2,0].tolist(),[0,0,0])
        z,_,_=prepare_h3(x,0,0,64,64,"stretch",size_mode="Width x Height",scale_to_mp=.1)
        self.assertEqual(z.shape,(5,64,64,3))
        ordered=list(H3MaskPuppeteer.INPUT_TYPES()["optional"])
        self.assertEqual(ordered[:4],["size_mode","output_width","output_height","scale_to_mp"])
    def test_grid_trim_and_vhs_timestamp(self):
        x = torch.arange(20).float().view(20,1,1,1).expand(-1,32,32,3)/20
        y,fps = prepare(x,"H3",2,13,0,0,0,0,"crop","ceil",{"loaded_fps":48,"source_fps":120})
        self.assertEqual((len(y), fps), (22,24))
        self.assertTrue(torch.equal(y[:6,0,0,0],x[[2,4,6,8,10,12],0,0,0]))
        self.assertTrue(torch.equal(y[-1],x[13]))
        self.assertEqual([snap(10,17,5,p) for p in ["floor","nearest","ceil"]],[5,5,22])
        with self.assertRaises(ValueError):
            prepare(x,"H3",1,20,0,0,0,0,"crop","ceil")

    def test_resize(self):
        x=torch.ones((1,16,32,3))
        for mode in ("crop","pad","stretch"):
            y, fps=prepare(x,"Universal",0,-1,30,0,32,32,mode,"ceil")
            self.assertEqual(y.shape,(1,32,32,3))
            self.assertEqual(fps,30)
            self.assertEqual(float(y[0,0,0,0]), float(mode!="pad"))

    def test_motion_and_outputs_500_1000(self):
        for n in (500,1000):
            x=torch.zeros((n,32,64,3))
            data={"shapes":[{"id":"a","x":.25,"y":.5,"width":.125,"height":.25,"type":"rectangle"}],
                  "motion":{"a":[[0,0,0,0,0],[n-1,.5,0,0,90]]}}
            out=H3MaskPuppeteer().generate_masks(x,mask_data=json.dumps(data))
            mask, clean, overlay, white, w, h, count, fps, audio, reference, clip=out
            self.assertIs(reference, overlay)
            self.assertEqual((w,h,count,fps,audio),(64,32,snap(n,17,5,"floor"),24.,None))
            self.assertEqual(mask[0,16,16],1)
            self.assertEqual(mask[-1,16,48],1)
            self.assertEqual(mask[-1,16,16],0)
            self.assertFalse(clean.any())
            self.assertEqual(float(overlay[0,16,16,0]),1.)
            self.assertEqual(white[0,16,16].tolist(),[1,1,1])
            self.assertEqual(mask.shape,(count,32,64))

    def test_namespace_and_storage(self):
        self.assertEqual(list(pkg.NODE_CLASS_MAPPINGS),["H3MaskPuppeteer","H3PartSplitter"])
        self.assertEqual(pkg.NODE_DISPLAY_NAME_MAPPINGS["H3MaskPuppeteer"],"H3 Mask inpaint Puppeteer")
        self.assertEqual(pkg.NODE_DISPLAY_NAME_MAPPINGS["H3PartSplitter"],"H3 Part Splitter")
        self.assertEqual(H3MaskPuppeteer.RETURN_NAMES[-1],"split")
        self.assertNotIn("mask_grow",H3MaskPuppeteer.INPUT_TYPES()["optional"])
        self.assertTrue(all(r.path.startswith("/h3_mask_puppeteer") for r in routes))
        data={"shapes":[],"motion":{"a":[[5,0,0,0,370]]}}
        save_backup("test",data)
        self.assertEqual(load_backup("test"),data)

    def test_native_video_selection_and_cache(self):
        clip = input_dir / "clip.mp4"
        clip.write_bytes(b"sample")
        (input_dir / "still.png").touch()
        self.assertEqual(video_files(), ["", "clip.mp4"])
        self.assertEqual(input_path("clip.mp4 [input]"), clip)
        for invalid in ("", "missing.mp4", "../outside.mp4", str(clip)):
            with self.assertRaises(ValueError):
                input_path(invalid)
        old_stamp = H3MaskPuppeteer.IS_CHANGED("clip.mp4", trim_start_seconds=0)
        x = torch.zeros((90, 32, 64, 3))
        node = H3MaskPuppeteer()
        with patch("puppeteer.animated_mask_node.decode_video", return_value=(x, {"loaded_fps":30}, None)) as decoder:
            args = dict(video_file="clip.mp4", unique_id="file")
            self.assertEqual(node.generate_masks(**args)[6:9], (56,24.,None))
            self.assertEqual(node.generate_masks(mask_data='{"shapes":[]}', **args)[6:9], (56,24.,None))
            decoder.assert_called_once()
            self.assertEqual(node.generate_masks(trim_start_seconds=1, trim_end_seconds=2, **args)[6:9], (22,24.,None))
            self.assertEqual(decoder.call_count, 2)
            self.assertEqual(node.generate_masks(x, video_info={"loaded_fps":48}, **args)[6:9], (39,24.,None))
            self.assertEqual(decoder.call_count, 2)
            self.assertEqual(node.generate_masks(output_width=65, **args)[4:7], (96,32,56))
            clip.write_bytes(b"replacement clip")
            self.assertNotEqual(H3MaskPuppeteer.IS_CHANGED("clip.mp4"), old_stamp)
            node.generate_masks(output_width=65, **args)
            self.assertEqual(decoder.call_count, 4)

    def test_seconds_trim_and_audio_cut_back_to_grid(self):
        x = torch.arange(90).float().view(90,1,1,1).expand(-1,32,64,3)/90
        rate = 480
        wave = torch.arange(rate*3).reshape(1,1,-1).float()
        info = {"loaded_fps":30}
        sound = {"waveform":wave, "sample_rate":rate}
        y, fps, synced = prepare_h3(x, 1, 2, 0, 0, "crop", info, sound)
        self.assertEqual((len(y),fps,synced["sample_rate"]),(22,24.,rate))
        self.assertTrue(torch.equal(y[0],x[30]))
        self.assertTrue(torch.equal(y[-1],x[56]))
        self.assertEqual(synced["waveform"].shape[-1], 22*rate//24)
        self.assertTrue(torch.equal(synced["waveform"],wave[..., 480:920]))
        with self.assertRaisesRegex(ValueError, "after trim start"):
            prepare_h3(x, 2, 1, 0, 0, "crop", info)
        with self.assertRaisesRegex(ValueError, "outside"):
            prepare_h3(x, 3, 0, 0, 0, "crop", info)

    def test_mask_grow_matches_disk_and_no_wrap(self):
        x = np.zeros((22, 33), dtype=np.float32)
        x[0, 0] = 1
        x[11, 12] = .7
        x[-2, -2] = .5
        yy, xx = np.ogrid[:22, :33]
        for r in (1, 4, 17, 100):
            expected = (yy**2+xx**2 <= r*r) | ((yy-11)**2+(xx-12)**2 <= r*r)
            np.testing.assert_array_equal(grow_mask(x, r), expected)
        self.assertIs(grow_mask(x, 0), x)
        self.assertFalse(grow_mask(np.zeros_like(x), 2).any())

    def test_mask_leaves_node_raw_without_grow_or_invert(self):
        x = torch.zeros((1, 32, 32, 3))
        data = {"shapes": [{"id": "a", "type": "rectangle", "x": .5, "y": .5,
                            "width": .25, "height": .25}]}
        node = H3MaskPuppeteer()
        mask, _, overlay, white, *_ = node.generate_masks(x, mask_data=json.dumps(data))
        self.assertEqual(mask[0, 16, 16], 1)   # inside the drawn shape
        self.assertEqual(mask[0, 16, 10], 0)   # not grown
        self.assertEqual(mask[0, 16, 0], 0)    # not inverted
        self.assertEqual(float(overlay[0, 16, 16, 0]), 1.)
        self.assertEqual(float(white[0, 16, 16, 0]), 1)
        self.assertEqual(float(white[0, 16, 10, 0]), 0)

    def test_mask_opacity_is_a_view_aid_only(self):
        # The editor fades the shape on its own canvas so the user can see the
        # picture underneath. That number must never reach the mask: a 50% mask
        # would tell the inpaint model that only half the area may change.
        x = torch.zeros((1, 32, 32, 3))
        shapes = [{"id": "a", "type": "rectangle", "x": .5, "y": .5,
                   "width": .25, "height": .25}]
        node = H3MaskPuppeteer()
        mask, _, overlay, white, *_ = node.generate_masks(
            x, mask_data=json.dumps({"shapes": shapes, "maskColor": "#00ff00"}))
        self.assertEqual(mask[0, 16, 16], 1)
        self.assertEqual(overlay[0, 16, 16].tolist(), [0., 1., 0.])
        self.assertEqual(white[0, 16, 16].tolist(), [1., 1., 1.])
        for opacity in (.5, .1, 0):
            shapes[0]["opacity"] = opacity
            mask, _, overlay, white, *_ = node.generate_masks(
                x, mask_data=json.dumps({"shapes": shapes, "maskColor": "#00ff00"}))
            self.assertEqual(float(mask[0, 16, 16]), 1., f"opacity {opacity} leaked")
            self.assertEqual(overlay[0, 16, 16].tolist(), [0., 1., 0.])
            self.assertEqual(white[0, 16, 16].tolist(), [1., 1., 1.])
            self.assertEqual(float(mask[0, 16, 0]), 0.)   # outside stays outside
        # Circles take the same rule.
        circle = {"shapes": [{"id": "c", "type": "circle", "x": .5, "y": .5,
                             "radius": .25, "opacity": .25}]}
        mask = H3MaskPuppeteer().generate_masks(x, mask_data=json.dumps(circle))[0]
        self.assertEqual(float(mask[0, 16, 16]), 1.)

    def test_reference_has_independent_colors_and_moves(self):
        x = torch.zeros((5, 32, 64, 3))
        shapes = [{"id": name, "type": "rectangle", "x": px, "y": .25,
                   "width": .125, "height": .25, "color": color}
                  for name, px, color in (("red",.25,"#ff0000"),("blue",.75,"#0000ff"))]
        data = {"shapes":shapes,"motion":{"red":[[0,0,0,0,0],[4,0,.5,0,0]],
                                          "blue":[[0,0,0,0,0],[4,-.25,0,0,0]]}}
        out = H3MaskPuppeteer().generate_masks(x, mask_data=json.dumps(data))
        mask, reference, clip = out[0], out[9], out[10]
        self.assertEqual(mask[0,8,16],1)
        self.assertEqual(mask[0,31,0],0)
        self.assertEqual(reference[0,31,0].tolist(),[0,0,0])
        self.assertEqual(reference[0,8,16].tolist(),[1,0,0])
        self.assertEqual(reference[0,8,48].tolist(),[0,0,1])
        self.assertEqual(reference[-1,24,16].tolist(),[1,0,0])
        self.assertEqual(reference[-1,8,32].tolist(),[0,0,1])
        self.assertEqual(reference[-1,8,48].tolist(),[0,0,0])
        self.assertEqual(H3MaskPuppeteer.RETURN_NAMES[-1],"split")
        self.assertEqual(H3MaskPuppeteer.RETURN_NAMES[9],"reference_video")
        self.assertEqual(H3MaskPuppeteer.RETURN_NAMES[6],"length")
        self.assertEqual((clip.length,clip["cursor"],clip["done_parts"]),(5,0,0))

    def _clip_24s(self):
        # A 24 s prepared clip: 576 frames, 48 kHz audio, frame index in pixel 0.
        x = torch.arange(576).float().view(576,1,1,1).expand(-1,4,4,3).contiguous()
        mask = (x[...,0] > 100).float()
        ref = x.clone()
        audio = {"waveform": torch.arange(576*2000).float().view(1,1,-1), "sample_rate": 48000}
        return make_clip(x, mask, ref, audio, 64, 32, 576, 24.)

    def test_splitter_chain_grid_frames_and_whole_second_badges(self):
        node = H3PartSplitter()
        first = node.split(self._clip_24s(), 10, 0)
        video, mask, ref, w, h, take, fps, sound, nxt, pin = first["result"]
        self.assertEqual((take, w, h, fps), (226, 64, 32, 24.))
        self.assertEqual(video.shape, (226, 4, 4, 3))
        self.assertEqual(float(video[-1,0,0,0]), 225.)   # ends on a real source frame
        self.assertEqual(sound["waveform"].shape[-1], 452000)  # 226/24 * 48000
        self.assertEqual(sound["sample_rate"], 48000)
        self.assertEqual(first["ui"]["text"], ["got 24 s  ->  this 9 s  ->  next 15 s"])

        second = node.split(nxt, 8, 0)
        take2 = second["result"][5]
        self.assertEqual(take2, 192)
        self.assertEqual(float(second["result"][0][0,0,0,0]), 226.)  # starts where part 1 ended
        self.assertEqual(second["result"][7]["waveform"].shape[-1], 384000)
        self.assertEqual(second["ui"]["text"], ["got 15 s  ->  this 8 s  ->  next 7 s"])

        third = node.split(second["result"][8], 0, 0)  # 0 = everything that is left
        self.assertEqual(third["result"][5], 158)   # already on the 17k+5 grid
        self.assertIsNone(third["result"][8])
        self.assertEqual(third["result"][7]["waveform"].shape[-1], 316000)
        self.assertEqual(third["ui"]["text"], ["got 7 s  ->  this 7 s  ->  done"])
        # Audio was cut on absolute sample boundaries: pieces rejoin without a gap.
        joined = torch.cat([first["result"][7]["waveform"], second["result"][7]["waveform"],
                            third["result"][7]["waveform"]], dim=-1)
        self.assertEqual(joined.shape[-1], 576*2000)
        self.assertEqual(float(joined[0,0,0]), 0.)
        self.assertEqual(float(joined[0,0,-1]), 576*2000-1)

    def test_splitter_seconds_requests_clamp_and_guard(self):
        node = H3PartSplitter()
        out = node.split(self._clip_24s(), 1000000, 0)  # more than the clip: take it all
        self.assertEqual(out["result"][5], 566)         # 576 floored to 17*33+5, never padded
        self.assertEqual(out["result"][8].length, 10)  # still a chainable remainder
        self.assertEqual(out["ui"]["text"], ["got 24 s  ->  this 24 s  ->  next <1 s"])
        tiny = make_clip(torch.zeros((6,2,2,3)), torch.zeros((6,2,2)), None, None, 2, 2, 6, 24.)
        first = node.split(tiny, 1, 0)                  # take 5, 1 frame would be left
        self.assertEqual(first["result"][5], 5)
        self.assertIsNone(first["result"][8])           # a <5-frame tail is reported, not chained
        self.assertIsNone(first["result"][7])           # audio stays None when there is none
        short = make_clip(torch.zeros((4,2,2,3)), torch.zeros((4,2,2)), None, None, 2, 2, 4, 24.)
        with self.assertRaisesRegex(ValueError, "Not enough frames"):
            node.split(short, 1, 0)
        with self.assertRaisesRegex(TypeError, "split"):
            node.split({"source_video": None}, 1, 0)

    def test_splitter_context_field_defaults_to_zero_and_snaps_to_runs(self):
        spec = H3PartSplitter.INPUT_TYPES()["required"]["context_length"]
        self.assertEqual(spec[0], "INT")            # same socket as Join Match
        self.assertEqual(spec[1]["default"], 0)     # fresh node = no extend stage
        self.assertEqual(spec[1]["min"], 0)
        self.assertEqual(spec[1]["max"], 4096)
        # The field takes any INT; only pinnable runs mean something, and every
        # other number lands on the run below it, like the extend node does.
        self.assertEqual([_snap_pin(v) for v in (0, 1, 4, 5, 17, 22, 30, 39, 40, 124, 500)],
                         [0, 1, 1, 5, 5, 22, 22, 39, 39, 124, 124])

    def test_splitter_masks_and_reference_follow_the_video(self):
        node = H3PartSplitter()
        out = node.split(self._clip_24s(), 5, 0)        # 5 s -> 122 -> floor 107
        video, mask, ref, take = out["result"][0], out["result"][1], out["result"][2], out["result"][5]
        self.assertEqual(take, 107)
        self.assertTrue(torch.equal(mask, (video[...,0] > 100).float()))
        self.assertTrue(torch.equal(ref, video))
        self.assertEqual(mask.shape, (107, 4, 4))

    def test_splitter_context_pin_chain_seamless_and_useful_seconds(self):
        # Stage 1: plain inpaint part, 10 s (context_length 0). Stage 2: extend
        # with a 39-frame pin. Stage 3: remainder with the same pin. Every seam
        # must land exactly on the cursor of the previous stage: no frame
        # skipped, no frame doubled.
        node = H3PartSplitter()
        # A forgotten 0 on the FIRST stage cannot break anything: with no
        # previous clip there is nothing to pin, so the cut is a plain one.
        first = node.split(self._clip_24s(), 10, 39)
        video1, take1, sound1, nxt1 = first["result"][0], first["result"][5], first["result"][7], first["result"][8]
        self.assertEqual((take1, nxt1["cursor"]), (226, 226))
        self.assertEqual(float(video1[0,0,0,0]), 0.)
        self.assertEqual(sound1["waveform"].shape[-1], 226*2000)

        second = node.split(nxt1, 8, 39)
        video2, take2, sound2, nxt2 = second["result"][0], second["result"][5], second["result"][7], second["result"][8]
        self.assertEqual(take2, 226)                    # 192 useful + 39 head, on grid
        self.assertEqual(float(video2[0,0,0,0]), 226-39)  # plate starts 39 frames early
        self.assertEqual(take2 - 39, 187)               # useful after the extend trims
        self.assertEqual(nxt2["cursor"], 226 + 187)
        self.assertEqual(float(video2[39,0,0,0]), 226.)   # first delivered frame = cursor
        # Audio skips the pinned head: it is exactly what reaches the final video.
        self.assertEqual(sound2["waveform"].shape[-1], 187*2000)
        self.assertEqual(float(sound2["waveform"][0,0,0]), 226*2000)

        third = node.split(nxt2, 0, 39)
        video3, take3, sound3, nxt3 = third["result"][0], third["result"][5], third["result"][7], third["result"][8]
        # Remaining source = 576-413 = 163; with the head the plate fits 202 -> 192,
        # so a 10-frame tail stays chainable, exactly like the pinless mode does.
        self.assertEqual(take3, 192)
        self.assertEqual(nxt3["cursor"], 566)
        self.assertEqual(float(video3[0,0,0,0]), 413-39)
        self.assertEqual(float(video3[39,0,0,0]), 413.)
        self.assertEqual(sound3["waveform"].shape[-1], 153*2000)
        # Delivered frames of the three stages tile the source with no overlap
        # and no gap; the 10-frame tail rides the remainder bundle.
        self.assertEqual(take1 + (take2-39) + (take3-39), 566)

    def test_splitter_publishes_the_pin_it_actually_uses(self):
        # The extend node has to pin exactly what the plate carries, so the node
        # hands the real number out on its own output: the request, clamped to
        # what the previous part delivered and snapped to a valid value.
        node = H3PartSplitter()
        PIN = 9   # the 'context_length' output slot
        first = node.split(self._clip_24s(), 10, 39)
        self.assertEqual(first["result"][PIN], 0)      # nothing to pin on stage 1
        second = node.split(first["result"][8], 8, 39)
        self.assertEqual(second["result"][PIN], 39)    # exactly what the plate pins
        # A number between the valid ones rounds down, and the output tells the
        # extend node the number that was really used, not the one that was asked.
        third = node.split(second["result"][8], 8, 30)
        self.assertEqual(third["result"][PIN], 22)
        # A pin longer than the previous part shrinks to that part, and the
        # output follows.
        tiny = node.split(make_clip(torch.zeros(60, 4, 4, 3), None, None, None,
                                    8, 8, 60, 24.), 1, 0)
        self.assertEqual(tiny["result"][PIN], 0)
        over = node.split(tiny["result"][8], 0, 39)
        self.assertEqual(over["result"][PIN], 22)
        # The schema keeps the field an INT so any future node can take it.
        spec = H3PartSplitter.INPUT_TYPES()["required"]["context_length"]
        self.assertEqual(spec[0], "INT")
        self.assertIn("EXACTLY", spec[1]["tooltip"])
        self.assertIn("5, 22, 39, 56", spec[1]["tooltip"])
        self.assertEqual(H3PartSplitter.RETURN_NAMES[-1], "context_length")
        self.assertEqual(H3PartSplitter.RETURN_TYPES[-1], "INT")

    def test_splitter_context_pin_snaps_like_extend_node(self):
        node = H3PartSplitter()
        # The pin follows the extend node's own rule: clamp to what the previous
        # stage actually delivered, then snap down to a pinnable run.
        first = node.split(self._clip_24s(), 10, 0)     # 226 delivered
        # An off-grid value lands on the run below it, exactly like the pack
        # warns and snaps ("30 frames is off the VAE grid; pinning 22").
        out = node.split(first["result"][8], 8, 30)
        self.assertEqual(float(out["result"][0][0,0,0,0]), 226-22)
        self.assertEqual(out["result"][5], 209)         # 187 useful + 22 head
        # A 22-frame stage 1 cannot offer a 39-frame pin: the head becomes 22.
        x = torch.arange(60).float().view(60,1,1,1).expand(-1,4,4,3).contiguous()
        short = node.split(make_clip(x, None, None, None, 8, 8, 60, 24.), 1, 0)
        self.assertEqual(short["result"][5], 22)
        second = node.split(short["result"][8], 0, 39)
        video2, take2 = second["result"][0], second["result"][5]
        self.assertEqual(float(video2[0,0,0,0]), 0.)    # head = 22 = whole previous part
        self.assertEqual(float(video2[22,0,0,0]), 22.)  # first delivered frame = cursor
        self.assertEqual(take2, 56)                     # floor17(38+22)
        self.assertIsNone(second["result"][8])          # 4 frames left, not chainable
        # 0 = no extend node: the cut is plain, plate starts on the cursor.
        out = node.split(first["result"][8], 8, 0)
        self.assertEqual(out["result"][5], 192)
        self.assertEqual(float(out["result"][0][0,0,0,0]), 226.)
        # An old saved graph may still carry "none" in this field: treated as 0.
        out = node.split(first["result"][8], 8, "none")
        self.assertEqual(out["result"][5], 192)
        # A part shorter than its pin is refused with a clear message: the last
        # 5-frame tail cannot pay for a 5-frame head, useful would be 0.
        second = node.split(self._clip_24s(), 10, 0)    # 226, cursor 226
        third = node.split(second["result"][8], 0, 0)   # 345, cursor 571, tail 5
        self.assertEqual((third["result"][5], third["result"][8]["cursor"]), (345, 571))
        with self.assertRaisesRegex(ValueError, "shorter than its pinned context"):
            node.split(third["result"][8], 0, 5)


if __name__=="__main__":
    torch.set_num_threads(1)
    unittest.main(verbosity=2)
