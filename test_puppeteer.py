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
            mask, clean, overlay, white, w, h, count, fps, audio, reference=out
            self.assertIs(reference, overlay)
            self.assertEqual((w,h,count,fps,audio),(64,32,snap(n,17,5,"ceil"),24.,None))
            self.assertEqual(mask[0,16,16],1)
            self.assertEqual(mask[-1,16,48],1)
            self.assertEqual(mask[-1,16,16],0)
            self.assertFalse(clean.any())
            self.assertEqual(float(overlay[0,16,16,0]),1.)
            self.assertEqual(white[0,16,16].tolist(),[1,1,1])
            self.assertEqual(mask.shape,(count,32,64))

    def test_namespace_and_storage(self):
        self.assertEqual(list(pkg.NODE_CLASS_MAPPINGS),["H3MaskPuppeteer"])
        self.assertEqual(pkg.NODE_DISPLAY_NAME_MAPPINGS["H3MaskPuppeteer"],"H3 Mask Puppeteer")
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
        old_stamp = H3MaskPuppeteer.IS_CHANGED("clip.mp4", trim_start_seconds=0, mask_grow=1)
        x = torch.zeros((90, 32, 64, 3))
        node = H3MaskPuppeteer()
        with patch("puppeteer.animated_mask_node.decode_video", return_value=(x, {"loaded_fps":30}, None)) as decoder:
            args = dict(video_file="clip.mp4", unique_id="file")
            self.assertEqual(node.generate_masks(**args)[6:9], (73,24.,None))
            self.assertEqual(node.generate_masks(mask_grow=2, **args)[6:9], (73,24.,None))
            decoder.assert_called_once()
            self.assertEqual(node.generate_masks(trim_start_seconds=1, trim_end_seconds=2, **args)[6:9], (39,24.,None))
            self.assertEqual(decoder.call_count, 2)
            self.assertEqual(node.generate_masks(x, video_info={"loaded_fps":48}, **args)[6:9], (56,24.,None))
            self.assertEqual(decoder.call_count, 2)
            self.assertEqual(node.generate_masks(output_width=65, **args)[4:7], (96,32,73))
            clip.write_bytes(b"replacement clip")
            self.assertNotEqual(H3MaskPuppeteer.IS_CHANGED("clip.mp4"), old_stamp)
            node.generate_masks(output_width=65, **args)
            self.assertEqual(decoder.call_count, 4)

    def test_seconds_trim_and_audio_keep_selected_interval_and_pad(self):
        x = torch.arange(90).float().view(90,1,1,1).expand(-1,32,64,3)/90
        rate = 480
        wave = torch.arange(rate*3).reshape(1,1,-1).float()
        info = {"loaded_fps":30}
        sound = {"waveform":wave, "sample_rate":rate}
        y, fps, synced = prepare_h3(x, 1, 2, 0, 0, "crop", info, sound)
        self.assertEqual((len(y),fps,synced["sample_rate"]),(39,24.,rate))
        self.assertTrue(torch.equal(y[0],x[30]))
        self.assertTrue(torch.equal(y[-1],x[59]))
        self.assertEqual(synced["waveform"].shape[-1], 39*rate//24)
        self.assertTrue(torch.equal(synced["waveform"][..., :rate],wave[..., rate:2*rate]))
        self.assertFalse(synced["waveform"][..., rate:].any())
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

    def test_grow_is_used_by_mask_and_overlays_after_inversion(self):
        x = torch.zeros((1, 32, 32, 3))
        data = {"shapes": [{"id": "a", "type": "rectangle", "x": .5, "y": .5,
                            "width": .25, "height": .25}]}
        node = H3MaskPuppeteer()
        args = dict(video=x, mask_data=json.dumps(data))
        mask, _, overlay, white, *_ = node.generate_masks(mask_grow=2, **args)
        self.assertEqual(mask[0, 16, 10], 1)
        self.assertEqual(mask[0, 16, 9], 0)
        self.assertEqual(mask[0, 10, 10], 0)
        self.assertEqual(float(overlay[0, 16, 10, 0]), 1.)
        self.assertEqual(float(white[0, 16, 10, 0]), 1)
        inv, *_ = node.generate_masks(mask_grow=2, invert=True, **args)
        self.assertEqual(inv[0, 16, 12], 1)
        self.assertEqual(inv[0, 16, 16], 0)

    def test_preview_color_leaves_h3_mask_unchanged(self):
        x = torch.zeros((1, 32, 32, 3))
        shapes = [{"id": "a", "type": "rectangle", "x": .5, "y": .5,
                   "width": .25, "height": .25}]
        node = H3MaskPuppeteer()
        mask, _, overlay, white, *_ = node.generate_masks(
            x, mask_data=json.dumps({"shapes": shapes, "maskColor": "#00ff00"}))
        self.assertEqual(mask[0,16,16], 1)
        self.assertEqual(overlay[0,16,16].tolist(), [0.,1.,0.])
        self.assertEqual(white[0,16,16].tolist(), [1.,1.,1.])
        shapes[0]["opacity"] = .5
        mask, _, overlay, *_ = node.generate_masks(
            x, mask_data=json.dumps({"shapes": shapes, "maskColor": "#00ff00"}))
        self.assertAlmostEqual(float(overlay[0,16,16,1]), float(mask[0,16,16]))

    def test_reference_has_independent_colors_and_moves(self):
        x = torch.zeros((5, 32, 64, 3))
        shapes = [{"id": name, "type": "rectangle", "x": px, "y": .25,
                   "width": .125, "height": .25, "color": color}
                  for name, px, color in (("red",.25,"#ff0000"),("blue",.75,"#0000ff"))]
        data = {"shapes":shapes,"motion":{"red":[[0,0,0,0,0],[4,0,.5,0,0]],
                                          "blue":[[0,0,0,0,0],[4,-.25,0,0,0]]}}
        out = H3MaskPuppeteer().generate_masks(x, mask_data=json.dumps(data), invert=True, mask_grow=1)
        mask, reference = out[0], out[-1]
        self.assertEqual(mask[0,31,0],1)
        self.assertEqual(reference[0,31,0].tolist(),[0,0,0])
        self.assertEqual(reference[0,8,16].tolist(),[1,0,0])
        self.assertEqual(reference[0,8,48].tolist(),[0,0,1])
        self.assertEqual(reference[-1,24,16].tolist(),[1,0,0])
        self.assertEqual(reference[-1,8,32].tolist(),[0,0,1])
        self.assertEqual(reference[-1,8,48].tolist(),[0,0,0])
        self.assertEqual(H3MaskPuppeteer.RETURN_NAMES[-1],"reference_video")
        self.assertEqual(H3MaskPuppeteer.RETURN_NAMES[6],"length")

if __name__=="__main__":
    torch.set_num_threads(1)
    unittest.main(verbosity=2)
