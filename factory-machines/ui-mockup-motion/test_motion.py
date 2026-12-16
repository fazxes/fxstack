"""Run from the workspace root: python3 -B -m unittest discover -s factory-machines/ui-mockup-motion."""

from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import motion


class MotionTests(unittest.TestCase):
    def test_width_counts_columns(self):
        motion.storyboard("┃…·".encode(), 3)
        with self.assertRaisesRegex(ValueError, "exceeds 3 columns"):
            motion.storyboard("┃界界".encode(), 3)

    def test_timeout_covers_both_output_modes(self):
        for terminal in (False, True):
            with self.subTest(terminal=terminal), self.assertRaisesRegex(ValueError, "within 1s"):
                motion.capture(["sh", "-c", "while :; do :; done"], Path.cwd(), 1, terminal=terminal)

    def test_pty_keeps_arguments_and_reports_failure(self):
        status, output = motion.capture(
            ["sh", "-c", 'printf "%s" "$1"; exit 7', "sh", "two words"],
            Path.cwd(), 2, terminal=True,
        )
        self.assertEqual((status, output), (7, b"two words"))

    def test_storyboard_plain_and_shows_selection(self):
        status, output = motion.capture(
            ["sh", str(motion.TEMPLATE), "--no-delay", "demo"],
            Path.cwd(), 2, terminal=True, width=48,
        )
        self.assertEqual(status, 0)
        motion.storyboard(output.replace(b"\r\n", b"\n"), 48)
        self.assertIn(b"> /help", output)
        self.assertIn(b"> /model", output)

    def test_video_arguments_cannot_change_tape_syntax(self):
        result = subprocess.run(
            [sys.executable, str(Path(motion.__file__)), "video", "test.sh", "demo; exit", "test.mp4", "--seconds", "1"],
            capture_output=True, timeout=5,
        )
        self.assertEqual(result.returncode, 1)
        self.assertIn(b"take names must", result.stderr)

    def test_new_keeps_existing_file(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as directory:
            output = Path(directory) / "take.sh"
            output.write_text("keep me")
            result = subprocess.run([sys.executable, str(Path(motion.__file__)), "new", str(output)],
                                    capture_output=True, timeout=5)
            self.assertEqual(result.returncode, 1)
            self.assertEqual(output.read_text(), "keep me")
