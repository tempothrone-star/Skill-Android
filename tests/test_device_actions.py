import importlib
from pathlib import Path
import sys
from unittest import TestCase, mock


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
actions = importlib.import_module("device_actions")

SCREEN = """<hierarchy rotation="0">
<node package="example" text="" resource-id="example:id/row" enabled="true"
      clickable="true" bounds="[10,10][90,90]">
  <node package="example" text="Open" enabled="true" bounds="[20,20][80,40]"/>
  <node package="example" content-desc="Open" enabled="true" bounds="[20,45][80,65]"/>
</node>
<node package="example" password="true" text="never-export" enabled="true" bounds="[0,0][20,20]">
  <node text="never-export-child" clickable="true" enabled="true" bounds="[1,1][19,19]"/>
</node>
</hierarchy>"""


class ScreenTests(TestCase):
    def test_labels_in_same_clickable_row_map_to_one_target_and_password_is_excluded(self):
        screen = actions.parse_screen(SCREEN)
        self.assertEqual(screen["packages"], ["example"])
        self.assertNotIn("never-export", str(screen))
        self.assertEqual(len(screen["elements"]), 3)
        with mock.patch.object(actions, "adb") as adb:
            self.assertEqual(actions.tap_element("adb", 4, screen["elements"], None, "Open"), {"tapped": [50, 50]})
        adb.assert_called_once_with("adb", "-t", "4", "shell", "input", "tap", "50", "50")

    def test_ambiguous_selector_does_not_tap(self):
        other = '<node text="Open" clickable="true" enabled="true" bounds="[0,100][80,180]"/>'
        screen = actions.parse_screen(SCREEN.replace("</hierarchy>", other + "</hierarchy>"))
        with mock.patch.object(actions, "adb") as adb:
            with self.assertRaisesRegex(actions.AdbError, "2 enabled, clickable matches"):
                actions.tap_element("adb", 4, screen["elements"], None, "Open")
            adb.assert_not_called()

    def test_text_inside_a_group_of_controls_is_not_a_tap_target(self):
        button = '<node text="Confirm" clickable="true" enabled="true" bounds="[20,70][80,80]"/>'
        screen = actions.parse_screen(SCREEN.replace('bounds="[20,45][80,65]"/>',
                                                     'bounds="[20,45][80,65]"/>' + button))
        with mock.patch.object(actions, "adb") as adb:
            with self.assertRaisesRegex(actions.AdbError, "0 enabled, clickable matches"):
                actions.tap_element("adb", 4, screen["elements"], None, "Open")
            adb.assert_not_called()

    def test_dump_cleans_private_temporary_file_after_failure(self):
        with mock.patch.object(actions, "capture", side_effect=["ERROR: not idle", ""]) as capture:
            with self.assertRaisesRegex(actions.AdbError, "Let animations finish"):
                actions.inspect_screen("adb", 2)
        dump, remove = (entry.args[0] for entry in capture.call_args_list)
        self.assertEqual(remove, ["adb", "-t", "2", "shell", "rm", "-f", dump[-1]])
        self.assertTrue(dump[-1].startswith("/data/local/tmp/android-adb-"))

    def test_empty_hierarchy_is_retried_once_before_any_action(self):
        with mock.patch.object(actions, "capture_hierarchy", side_effect=["", SCREEN]) as capture, \
                mock.patch.object(actions.time, "sleep"):
            self.assertEqual(actions.inspect_screen("adb", 2)["packages"], ["example"])
        self.assertEqual(capture.call_count, 2)


class GuardrailTests(TestCase):
    def screen(self, label, *, recipient="Recipient A", package="example", password=False):
        xml = (f'<hierarchy><node package="{package}" text="{recipient}" enabled="true" bounds="[0,0][100,40]"/>'
               f'<node package="{package}" text="{label}" clickable="true" enabled="true" bounds="[0,40][100,80]"/>'
               + ('<node password="true" text="private input"/>' if password else '') + '</hierarchy>')
        return actions.parse_screen(xml)

    def test_review_is_required_and_bound_to_the_current_device_and_recipient(self):
        first = self.screen("Send")["elements"]
        second = self.screen("Send", recipient="Recipient B")["elements"]
        with mock.patch.object(actions, "adb") as adb:
            review = actions.tap_element("adb", 7, first, None, "Send", screen_only=True, scope="phone-a")
            self.assertEqual(review["decision"], "review")
            adb.assert_not_called()
            for items, scope in ((first, "phone-b"), (second, "phone-a")):
                with self.assertRaisesRegex(actions.AdbError, "does not match"):
                    actions.tap_element("adb", 7, items, None, "Send", approval=review["approval"], scope=scope)
            with self.assertRaisesRegex(actions.AdbError, "tap-node --review"):
                actions.tap_element("adb", 7, first, None, "Send", scope="phone-a")
            adb.assert_not_called()
            actions.tap_element("adb", 7, first, None, "Send", approval=review["approval"], scope="phone-a")
            adb.assert_called_once()

    def test_system_and_password_prompts_cannot_be_approved_by_review_code(self):
        for screen in (self.screen("Allow", package="com.android.permissioncontroller"),
                       self.screen("Continue", password=True), self.screen("Factory reset")):
            label = screen["elements"][1]["text"]
            with mock.patch.object(actions, "adb") as adb:
                verdict = actions.tap_element("adb", 7, screen["elements"], None, label, screen_only=True,
                                              password_field=screen["password_field"])
                self.assertEqual(verdict["decision"], "manual")
                self.assertNotIn("approval", verdict)
                with self.assertRaisesRegex(actions.AdbError, "on the phone"):
                    actions.tap_element("adb", 7, screen["elements"], None, label, approval="0" * 24,
                                        password_field=screen["password_field"])
                adb.assert_not_called()

    def test_continue_depends_on_the_visible_task_context(self):
        ordinary = self.screen("Continue", recipient="Choose font size")["elements"]
        payment = self.screen("Continue", recipient="Review your payment")["elements"]
        self.assertEqual(actions.tap_element("adb", 7, ordinary, None, "Continue", screen_only=True)["decision"], "allow")
        self.assertEqual(actions.tap_element("adb", 7, payment, None, "Continue", screen_only=True)["decision"], "review")

    def test_system_overlay_blocks_regular_target_even_without_its_own_label(self):
        items = self.screen("Continue")["elements"]
        result = actions.tap_element("adb", 7, items, None, "Continue", screen_only=True,
                                     screen_packages=("example", "com.android.permissioncontroller"))
        self.assertEqual(result["decision"], "manual")


class IndicatorTests(TestCase):
    def test_companion_verification_reports_unreadable_flags_separately(self):
        responses = ["Broadcast completed: result=1", "1", "0", actions.AdbError("unsupported")]
        with mock.patch.object(actions, "adb", side_effect=responses) as adb:
            state = actions.companion_status("adb", 3)
        self.assertEqual(state, {"adb_connected": True, "companion_verified": True, "developer_options": "on",
                                 "usb_debugging": "off", "wireless_debugging": "unavailable"})
        self.assertIn("com.skillandroid.indicator.VERIFY_SETUP", adb.call_args_list[0].args)

    def test_matching_session_shows_refreshes_and_clears_with_targeted_broadcast(self):
        with mock.patch.object(actions, "adb", return_value="Broadcast completed: result=1") as adb:
            start = actions.automation_indicator("adb", 2, "start", None)
            self.assertRegex(start["session"], r"^[a-f0-9]{16}$")
            refresh = actions.automation_indicator("adb", 2, "refresh", start["session"])
            stop = actions.automation_indicator("adb", 2, "stop", start["session"])
            self.assertEqual(refresh, start)
            self.assertEqual(stop, {"indicator": "stopped", "session": start["session"]})
        for call, expected in zip(adb.call_args_list, ("SHOW", "SHOW", "CLEAR")):
            self.assertEqual(call.args[:6], ("adb", "-t", "2", "shell", "am", "broadcast"))
            self.assertIn(f"com.skillandroid.indicator.{expected}", call.args)
            self.assertEqual(call.args[-1], start["session"])

    def test_phone_opt_in_and_notification_permission_are_reported_separately(self):
        for code, text in ((0, "did not respond"), (2, "enable the activity indicator"),
                           (3, "Allow Agent Activity notifications")):
            with mock.patch.object(actions, "adb", return_value=f"Broadcast completed: result={code}"):
                with self.assertRaisesRegex(actions.AdbError, text):
                    actions.automation_indicator("adb", 2, "start", None)
