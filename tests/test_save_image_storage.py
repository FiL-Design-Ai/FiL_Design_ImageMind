"""Independent checks for the node's supported encoders and save paths."""

import json
import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from FiL_Design_ImageMind.common import save_image_storage as storage
from FiL_Design_ImageMind.common.save_image_roots import folder_paths


class SaveImageTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        home = Path(temp.name)
        self.output = home / "output"
        preview = home / "preview.png"
        Image.new("RGB", (19, 13), "#bfdf41").save(preview)
        self.frame = storage.Frame(
            "example", preview, 0, "batch", 19, 13, "portraits/source.png", "caption",
            {}, {"1": {"class_type": "Test"}}, {"workflow": {"nodes": []}},
            {"seed": 18446744073709551615, "steps": 20, "sampler": "euler"},
        )
        output_dir = patch.object(folder_paths, "get_output_directory", return_value=str(self.output))
        output_dir.start()
        self.addCleanup(output_dir.stop)

    def save(self, **overrides):
        return storage.save_frame(self.frame, storage.read_settings(overrides))

    def test_batch_and_counter(self):
        options = dict(pattern="{seed}_{batch}_{counter}", txt=True, meta=True)
        a = self.save(**options)
        b = self.save(**options)
        self.frame.index += 1
        c = self.save(**options)
        self.assertEqual(a["path"], "18446744073709551615_1_0001.png")
        self.assertEqual(b["path"], "18446744073709551615_1_0002.png")
        self.assertEqual(c["path"], "18446744073709551615_2_0002.png")
        self.assertEqual(a["seed"], "18446744073709551615")
        self.assertEqual((self.output / a["path"]).with_suffix(".txt").read_text("utf-8"), "caption")
        meta = json.loads((self.output / a["path"]).with_suffix(".json").read_text("utf-8"))
        self.assertEqual(meta["width"], 19)

    def test_collision_policies(self):
        options = dict(pattern="sole_image")
        first = self.save(**options)
        self.assertEqual(first["status"], "saved")
        path = self.output / first["path"]
        first_encoding = path.read_bytes()
        self.assertEqual(self.save(**options, conflict="Skip")["status"], "skipped")
        self.assertEqual(self.save(**options, conflict="Overwrite", civitai=True)["status"], "confirm")
        self.assertEqual(path.read_bytes(), first_encoding)
        confirmed = storage.save_frame(
            self.frame, storage.read_settings({**options, "conflict": "Overwrite", "civitai": True}),
            confirmed=True,
        )
        self.assertEqual(confirmed["path"], first["path"])
        self.assertNotEqual(path.read_bytes(), first_encoding)

    def test_parallel_saves_choose_distinct_paths(self):
        with ThreadPoolExecutor(max_workers=4) as executor:
            results = list(executor.map(lambda _: self.save(pattern="event_{counter}"), range(8)))
        self.assertEqual(len({result["path"] for result in results}), 8)
        self.assertTrue(all(result["status"] == "saved" for result in results))

    def test_paths_rejected(self):
        for config in (
            {"folder": "../outside"}, {"folder": r"C:\Windows"}, {"folder": "//server/share"},
            {"pattern": "../../escape"}, {"pattern": "con"}, {"pattern": "name.txt:alternate"},
            {"autoDir": "../bad"}, {"folder": "/"},
        ):
            with self.subTest(config=config), self.assertRaises(ValueError):
                self.save(**config)
        self.assertEqual(list(self.output.rglob("*.png")), [])

    def test_accepts_absolute_folder_inside_output(self):
        nested = self.output / "output" / "Экспорт"
        result = self.save(folder=str(nested), pattern="preview")
        self.assertEqual(result["path"], "output/Экспорт/preview.png")
        self.assertTrue((nested / "preview.png").is_file())

    def test_rejects_absolute_folder_outside_output(self):
        other = self.output.parent / "other"
        with self.assertRaisesRegex(ValueError, "must be inside the configured ComfyUI output"):
            self.save(folder=str(other))
        self.assertFalse(other.exists())

    def test_saves_and_resolves_collisions_inside_selected_root(self):
        archive = self.output.parent / "archive"
        archive.mkdir()
        with patch.dict(os.environ, FIL_SAVE_IMAGE_ROOTS=json.dumps({"Архив": str(archive)})):
            legacy = self.save(folder="output/Финалы", pattern="test")
            options = {"root": "Архив", "folder": "output/Финалы", "pattern": "test"}
            external = self.save(**options)
            self.assertEqual(legacy["path"], external["path"])
            self.assertNotIn("file_path", legacy)
            self.assertEqual(external["root_id"], "Архив")
            self.assertEqual(Path(external["file_path"]), archive / external["path"])
            self.assertTrue((archive / external["path"]).is_file())
            self.assertTrue((self.output / legacy["path"]).is_file())
            self.assertEqual(external["type"], "temp")
            self.assertEqual(external["filename"], self.frame.preview.name)
            self.assertEqual(self.frame.last_location, ("Архив", archive / "Финалы"))
            self.assertEqual(self.save(**options, conflict="Skip")["status"], "skipped")
            self.assertEqual(self.save(**options, conflict="Overwrite")["status"], "confirm")
            self.assertEqual(self.save(**options)["path"], "Финалы/test_0002.png")
            with self.assertRaisesRegex(ValueError, "inside the selected save location"):
                self.save(root="Архив", folder=str(self.output), pattern="outside")
            with self.assertRaisesRegex(ValueError, "not authorized"):
                self.save(root="unknown")
            with self.assertRaisesRegex(ValueError, "not authorized"):
                self.save(root=str(archive))
            with self.assertRaisesRegex(ValueError, "not authorized"):
                self.save(root={"id": "Архив"})
            self.assertFalse((self.output / "outside.png").exists())

    def test_reparse_point_rejected(self):
        outside = self.output.parent / "outside"
        outside.mkdir()
        self.output.mkdir()
        try:
            (self.output / "alias").symlink_to(outside, target_is_directory=True)
        except OSError:
            self.skipTest("Test process cannot create symbolic links.")
        with self.assertRaises(ValueError):
            self.save(folder="alias")
        with self.assertRaises(ValueError):
            self.save(folder=str(self.output / "alias"))
        self.assertEqual(list(outside.iterdir()), [])

    def test_all_encoders(self):
        for fmt in storage.supported_formats():
            with self.subTest(fmt=fmt):
                result = self.save(fmt=fmt, pattern="{input}", subfolders=True, civitai=True,
                                   lossWeb=True, print=True)
                self.assertEqual(result["path"], f"portraits/source.{fmt.lower()}")
                output = self.output / result["path"]
                self.assertEqual(output.stat().st_size, result["bytes"])
                with Image.open(output) as picture:
                    self.assertEqual(picture.size, (19, 13))
                    picture.load()
                    if fmt in ("PNG", "WEBP", "JXL"):
                        self.assertEqual(picture.getpixel((0, 0)), (191, 223, 65))
                    if fmt == "PNG":
                        self.assertEqual(json.loads(picture.info["workflow"]), {"nodes": []})
                        self.assertIn("Seed: 18446744073709551615", picture.info["parameters"])
                    if fmt == "WEBP":
                        self.assertEqual(picture.getexif()[0x010E], 'Workflow:{"nodes": []}')
                    if fmt == "JPG":
                        self.assertEqual(picture.info["dpi"], (300, 300))

    def test_metadata_strip(self):
        result = self.save(strip=True, civitai=True)
        with Image.open(self.output / result["path"]) as picture:
            self.assertNotIn("workflow", picture.info)
            self.assertNotIn("parameters", picture.info)

    def test_seed_follows_image_branch(self):
        graph = {
            "7": {"inputs": {"images": ["6", 0]}},
            "6": {"inputs": {"samples": ["4", 0]}},
            "4": {"inputs": {"seed": ["3", 0], "steps": 23}},
            "3": {"inputs": {"seed": 987654321}},
            "1": {"inputs": {"seed": 123}},
        }
        self.assertEqual(storage.generation_data(graph, "7"), {"seed": 987654321, "steps": 23})


if __name__ == "__main__":
    unittest.main()
