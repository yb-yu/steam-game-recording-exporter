import os
import tempfile
import unittest
from unittest.mock import Mock, patch

import pytest
import questionary
import steamexporter
from prompt_toolkit.application import create_app_session
from prompt_toolkit.input import create_pipe_input
from prompt_toolkit.output import DummyOutput
from typer.testing import CliRunner

ENTER = "\r"
ESCAPE = "\x1b"
DOWN = "\x1b[B"


def stub_logging(exporter, verbose=False):
    exporter.logger = Mock()
    exporter.log_file = "test.log"
    exporter._console_handler = Mock()


class InteractiveSessionTests(unittest.TestCase):
    @patch("steamexporter.run_export", return_value=0)
    @patch("steamexporter.questionary.confirm", return_value=object())
    @patch("steamexporter.questionary.path", return_value=object())
    @patch("steamexporter.questionary.select", return_value=object())
    @patch(
        "steamexporter._ask",
        side_effect=["export", "all", "all", "all", "output", True, 2, False, True],
    )
    def test_all_games_reaches_export_with_integer_worker_default(
        self, ask, select, path, confirm, run_export
    ):
        clips = [
            "clip_10_20260731_120000",
            "clip_20_20260731_120001",
        ]
        exporter = Mock(max_workers=2, group_by_game=False)
        exporter.get_clip_folders.return_value = clips
        exporter.get_game_name.side_effect = lambda game_id: f"Game {game_id}"

        result = steamexporter.interactive_session(
            exporter, "userdata", "default-output", show_progress=True
        )

        output = os.path.abspath("output")
        self.assertEqual(result, 0)
        media_choices = select.call_args_list[1].kwargs["choices"]
        self.assertEqual(select.call_args_list[1].args[0], "Which Steam recordings?")
        self.assertEqual(media_choices[0].title, "Background recordings (default)")
        self.assertIn("may be overwritten", media_choices[0].description)
        self.assertEqual(media_choices[2].title, "Saved clips (manually created)")
        self.assertIn("HDD source: 1-2", select.call_args_list[-1].args[0])
        self.assertIn("HDD sources", select.call_args_list[-1].kwargs["choices"][0].description)
        self.assertEqual(select.call_args_list[-1].kwargs["default"], 2)
        exporter.save_preferences.assert_called_once_with(output, 2)
        self.assertTrue(exporter.group_by_game)
        self.assertFalse(confirm.call_args_list[0].kwargs["default"])
        run_export.assert_called_once_with(exporter, clips, output, False, True)

    @patch("steamexporter.run_export", return_value=0)
    @patch("steamexporter.questionary.confirm", return_value=object())
    @patch("steamexporter.questionary.path", return_value=object())
    @patch("steamexporter.questionary.select", return_value=object())
    @patch(
        "steamexporter._ask",
        side_effect=["export", "background", "all", "output", False, 1,
                     steamexporter._BACK, 2, False, True],
    )
    def test_back_from_delete_returns_to_worker_screen(
        self, ask, select, path, confirm, run_export
    ):
        clips = ["clip_10_20260731_120000"]
        exporter = Mock(max_workers=1, group_by_game=False)
        exporter.get_clip_folders.return_value = clips

        result = steamexporter.interactive_session(
            exporter, "userdata", "default-output", show_progress=True
        )

        worker_prompts = [
            call.args[0] for call in select.call_args_list
            if call.args[0].startswith("How many parallel workers?")
        ]
        self.assertEqual(result, 0)
        self.assertEqual(len(worker_prompts), 2)
        run_export.assert_called_once_with(
            exporter, clips, os.path.abspath("output"), False, True
        )

    @patch("steamexporter.run_export", return_value=0)
    @patch("steamexporter.questionary.confirm", return_value=object())
    @patch("steamexporter.questionary.path", return_value=object())
    @patch("steamexporter.questionary.select", return_value=object())
    @patch(
        "steamexporter._ask",
        side_effect=["export", "background", "all", "first-output",
                     steamexporter._BACK, "second-output", True,
                     steamexporter._BACK, False, 2, False, True],
    )
    def test_back_navigation_can_change_output_and_grouping(
        self, ask, select, path, confirm, run_export
    ):
        clips = ["clip_10_20260731_120000"]
        exporter = Mock(max_workers=2, group_by_game=True)
        exporter.get_clip_folders.return_value = clips

        result = steamexporter.interactive_session(
            exporter, "userdata", "default-output", show_progress=True
        )

        self.assertEqual(result, 0)
        self.assertEqual(path.call_count, 2)
        self.assertFalse(exporter.group_by_game)
        self.assertTrue(confirm.call_args_list[0].kwargs["default"])
        run_export.assert_called_once_with(
            exporter, clips, os.path.abspath("second-output"), False, True
        )


@pytest.fixture
def terminal():
    """Run real prompts against scripted key presses."""
    with create_pipe_input() as keys, create_app_session(input=keys, output=DummyOutput()):
        yield keys


PROMPTS = {
    "select": (lambda: questionary.select("Test", choices=["One", "Two"]), "One"),
    "checkbox": (lambda: questionary.checkbox("Test", choices=["One", "Two"]), []),
    "path": (lambda: questionary.path("Test", default="folder"), "folder"),
    "confirm": (lambda: questionary.confirm("Test", default=False), False),
}


@pytest.mark.parametrize("make_prompt, default", PROMPTS.values(), ids=PROMPTS.keys())
def test_every_prompt_type_handles_enter_and_escape(terminal, make_prompt, default):
    terminal.send_text(ENTER)
    assert steamexporter._ask(make_prompt()) == default

    terminal.send_text(ESCAPE)
    assert steamexporter._ask(make_prompt(), allow_back=True) is steamexporter._BACK

    terminal.send_text(ESCAPE)
    with pytest.raises(steamexporter.typer.Exit):
        steamexporter._ask(make_prompt())


def test_export_menu_runs_with_real_prompts(terminal, exporter, steam_tree, output_dir):
    clip = steam_tree.add_clip("bg_570_20250102_030405", kind="video")
    # action, media, scope, output (Esc back to scope), scope, output,
    # layout, workers, delete, confirm
    terminal.send_text(ENTER * 3 + ESCAPE + ENTER * 6)

    with patch("steamexporter.run_export", return_value=0) as run_export:
        result = steamexporter.interactive_session(
            exporter, str(steam_tree), str(output_dir), show_progress=False
        )

    assert result == 0
    run_export.assert_called_once_with(exporter, [str(clip)], str(output_dir), False, False)


def test_cleanup_menu_runs_with_real_prompts(terminal, exporter, steam_tree, output_dir):
    clip = steam_tree.add_clip("bg_570_20250102_030405", kind="video")
    # move to cleanup, then action, media, scope, output, dry run
    terminal.send_text(DOWN * 2 + ENTER * 5)

    with patch("steamexporter.run_cleanup", return_value=0) as run_cleanup:
        result = steamexporter.interactive_session(
            exporter, str(steam_tree), str(output_dir), show_progress=False
        )

    assert result == 0
    run_cleanup.assert_called_once_with(exporter, [str(clip)], str(output_dir), True, False)


def test_menu_error_reports_the_cause_and_log(config_dir, steam_tree, monkeypatch):
    monkeypatch.setattr(steamexporter.SteamGameRecordingExporter, "setup_logging", stub_logging)
    with patch("steamexporter.sys") as fake_sys, \
            patch("steamexporter.interactive_session", side_effect=RuntimeError("menu broke")):
        fake_sys.stdin.isatty.return_value = fake_sys.stdout.isatty.return_value = True
        result = CliRunner().invoke(steamexporter.app, ["--userdata-path", str(steam_tree)])

    assert result.exit_code == 2, result.output
    assert "menu broke" in result.output
    assert "test.log" in result.output


class SettingsTests(unittest.TestCase):
    @patch("steamexporter.run_cleanup", return_value=0)
    def test_cli_overrides_environment_then_saved_defaults(self, run_cleanup):
        with tempfile.TemporaryDirectory() as temp:
            config_dir = os.path.join(temp, "config")
            os.makedirs(config_dir)
            saved_output = os.path.join(temp, "saved")
            env_output = os.path.join(temp, "environment")
            cli_output = os.path.join(temp, "cli")
            settings_file = os.path.join(config_dir, "settings.json")
            with open(settings_file, "w", encoding="utf-8") as f:
                steamexporter.json.dump(
                    {"output_dir": saved_output, "workers": 2}, f
                )

            userdata = os.path.join(temp, "userdata")
            dash = os.path.join(
                userdata, "123", "gamerecordings", "clips",
                "clip_570_20260731_120000", "dash",
            )
            os.makedirs(dash)
            with open(os.path.join(dash, "session.mpd"), "w", encoding="utf-8") as f:
                f.write("<MPD/>")

            cls = steamexporter.SteamGameRecordingExporter
            args = ["--userdata-path", userdata, "--cleanup-only", "--dry-run"]
            runner = CliRunner()
            with patch.object(cls, "CONFIG_DIR", config_dir), \
                    patch.object(cls, "GAME_IDS_FILE", os.path.join(config_dir, "GameIDs.json")), \
                    patch.object(cls, "SETTINGS_FILE", settings_file), \
                    patch.object(cls, "setup_logging", stub_logging):
                environment = runner.invoke(
                    steamexporter.app,
                    args,
                    env={
                        "STEAM_EXPORTER_OUTPUT_DIR": env_output,
                        "STEAM_EXPORTER_WORKERS": "3",
                    },
                )
                self.assertEqual(environment.exit_code, 0, environment.output)
                exporter, _, output, _, _ = run_cleanup.call_args.args
                self.assertEqual(output, env_output)
                self.assertEqual(exporter.max_workers, 3)

                run_cleanup.reset_mock()
                command_line = runner.invoke(
                    steamexporter.app,
                    args + ["--output", cli_output, "--workers", "1"],
                    env={
                        "STEAM_EXPORTER_OUTPUT_DIR": env_output,
                        "STEAM_EXPORTER_WORKERS": "3",
                    },
                )
                self.assertEqual(command_line.exit_code, 0, command_line.output)
                exporter, _, output, _, _ = run_cleanup.call_args.args
                self.assertEqual(output, cli_output)
                self.assertEqual(exporter.max_workers, 1)

                run_cleanup.reset_mock()
                saved = runner.invoke(
                    steamexporter.app,
                    args,
                    env={
                        "STEAM_EXPORTER_OUTPUT_DIR": "",
                        "STEAM_EXPORTER_WORKERS": "",
                    },
                )
                self.assertEqual(saved.exit_code, 0, saved.output)
                exporter, _, output, _, _ = run_cleanup.call_args.args
                self.assertEqual(output, saved_output)
                self.assertEqual(exporter.max_workers, 2)

    def test_environment_default_does_not_start_a_noninteractive_export(self):
        with tempfile.TemporaryDirectory() as temp:
            cls = steamexporter.SteamGameRecordingExporter
            config_dir = os.path.join(temp, "config")
            with patch.object(cls, "CONFIG_DIR", config_dir), \
                    patch.object(cls, "GAME_IDS_FILE", os.path.join(config_dir, "GameIDs.json")), \
                    patch.object(cls, "SETTINGS_FILE", os.path.join(config_dir, "settings.json")), \
                    patch.object(cls, "setup_logging", stub_logging):
                result = CliRunner().invoke(
                    steamexporter.app,
                    ["--userdata-path", temp],
                    env={"STEAM_EXPORTER_OUTPUT_DIR": os.path.join(temp, "output")},
                )

        self.assertEqual(result.exit_code, 2, result.output)
        self.assertIn("No action given", result.output)


class ActiveRecordingTests(unittest.TestCase):
    def setUp(self):
        self.exporter = steamexporter.SteamGameRecordingExporter.__new__(
            steamexporter.SteamGameRecordingExporter
        )
        self.exporter.logger = Mock()
        self.exporter.max_workers = 2
        self.exporter.group_by_game = False

    @staticmethod
    def make_recording(root, name, active=False):
        folder = os.path.join(root, name)
        dash = os.path.join(folder, "dash")
        os.makedirs(dash)
        for filename in (
            "session.mpd",
            "init-stream0.m4s",
            "init-stream1.m4s",
            "chunk-stream0-00001.m4s",
            "chunk-stream1-00001.m4s",
        ):
            with open(os.path.join(dash, filename), "wb") as f:
                f.write(b"data")
        if active:
            with open(os.path.join(dash, "chunk-stream0-00002.m4s.tmp"), "wb") as f:
                f.write(b"still recording")
        return folder

    def test_active_video_store_skips_background_but_not_saved_clips(self):
        with tempfile.TemporaryDirectory() as temp:
            video = os.path.join(temp, "video")
            clips = os.path.join(temp, "clips")
            old_background = self.make_recording(video, "bg_10_20260731_120000")
            self.make_recording(video, "bg_20_20260731_120001", active=True)
            saved_clip = self.make_recording(clips, "clip_10_20260731_120002")
            output = os.path.join(temp, "output")
            self.exporter.describe_clip = Mock(side_effect=os.path.basename)
            self.exporter.get_game_name = Mock(return_value="Test Game")
            self.exporter.process_single_clip = Mock(return_value=(True, "done"))

            results = self.exporter.process_clips_batch(
                [old_background, saved_clip], output, show_progress=False
            )

            self.assertEqual(results["successful"], [saved_clip])
            self.assertEqual(results["failed"], [])
            self.assertEqual(results["skipped"][0][0], old_background)
            self.assertEqual(self.exporter.process_single_clip.call_count, 1)
            self.assertEqual(self.exporter.process_single_clip.call_args.args[0], saved_clip)

    def test_active_recording_is_not_deleted(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = self.make_recording(
                os.path.join(temp, "video"), "bg_10_20260731_120000", active=True
            )

            self.assertFalse(self.exporter.delete_source_folder(folder))
            self.assertTrue(os.path.isdir(folder))
            self.exporter.logger.warning.assert_called_once()

            stale_chunk = os.path.join(
                folder, "dash", "chunk-stream0-00002.m4s.tmp"
            )
            os.utime(stale_chunk, (0, 0))
            self.assertFalse(self.exporter.is_recording_active(folder))
            self.assertTrue(self.exporter.delete_source_folder(folder))
            self.assertFalse(os.path.exists(folder))

    def test_chunk_disappearing_during_read_is_skipped_and_temp_is_cleaned(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = self.make_recording(
                os.path.join(temp, "clips"), "clip_10_20260731_120000"
            )
            missing = os.path.join(folder, "dash", "chunk-stream0-00001.m4s")
            output = os.path.join(temp, "output")
            def fail_after_chunk_disappears(*args, **kwargs):
                os.remove(missing)
                raise steamexporter.subprocess.CalledProcessError(
                    1, args[0], stderr=f"No such file or directory: {missing}"
                )

            self.exporter.check_converted_exists = Mock(return_value=None)
            self.exporter.get_clip_duration = Mock(return_value=0.0)
            self.exporter.get_game_name = Mock(return_value="Test Game")
            self.exporter._run_ffmpeg = Mock(side_effect=fail_after_chunk_disappears)
            success, message = self.exporter.process_single_clip(folder, output)

            self.assertIsNone(success)
            self.assertIn("changed while FFmpeg was reading", message)
            self.assertFalse(any(name.startswith(".temp") for name in os.listdir(output)))

    def test_multi_session_recording_keeps_concat_fallback(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = os.path.join(temp, "clips", "clip_10_20260731_120000")
            for session in ("session-1", "session-2"):
                dash = os.path.join(folder, session)
                os.makedirs(dash)
                for filename in (
                    "session.mpd",
                    "init-stream0.m4s",
                    "init-stream1.m4s",
                    "chunk-stream0-00001.m4s",
                    "chunk-stream1-00001.m4s",
                ):
                    with open(os.path.join(dash, filename), "wb") as f:
                        f.write(b"data")

            output = os.path.join(temp, "output")
            self.exporter.check_converted_exists = Mock(return_value=None)
            self.exporter.get_clip_duration = Mock(return_value=0.0)
            self.exporter.get_game_name = Mock(return_value="Test Game")

            def fake_ffmpeg(command, *args):
                with open(command[-1], "wb") as f:
                    f.write(b"output")

            self.exporter._run_ffmpeg = Mock(side_effect=fake_ffmpeg)
            success, _ = self.exporter.process_single_clip(folder, output)

            self.assertTrue(success)
            self.assertEqual(self.exporter._run_ffmpeg.call_count, 3)
            first_command = self.exporter._run_ffmpeg.call_args_list[0].args[0]
            self.assertIn("concat", first_command)
            self.assertFalse(any(part.startswith("concatf:") for part in first_command))


if __name__ == "__main__":
    unittest.main()
