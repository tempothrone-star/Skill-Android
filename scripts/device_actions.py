"""Screen inspection and a user-enabled Android activity indicator."""

import re
import secrets
import time
from xml.etree import ElementTree

from guardrails import review_tap
from host_tools import AdbError, adb, capture


COMPANION_PACKAGE = "com.skillandroid.indicator"
BOUNDS = re.compile(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]")


def companion_status(binary, transport_id):
    output = adb(binary, "-t", str(transport_id), "shell", "am", "broadcast", "--user", "current",
                 "-n", f"{COMPANION_PACKAGE}/.IndicatorReceiver", "-a", f"{COMPANION_PACKAGE}.VERIFY_SETUP")
    if not re.search(r"Broadcast completed: result=1(?:[,\s]|$)", output):
        raise AdbError("The companion did not respond. Open Agent Activity 1.4 or later on this device.")

    names = {"developer_options": "development_settings_enabled", "usb_debugging": "adb_enabled",
             "wireless_debugging": "adb_wifi_enabled"}
    report = {"adb_connected": True, "companion_verified": True}
    for label, key in names.items():
        try:
            raw = adb(binary, "-t", str(transport_id), "shell", "settings", "get", "global", key)
        except AdbError:
            raw = None
        report[label] = {"1": "on", "0": "off"}.get(raw, "unavailable")
    return report


def automation_indicator(binary, transport_id, operation, session):
    session = session or secrets.token_hex(8)
    action = "CLEAR" if operation == "stop" else "SHOW"
    output = adb(binary, "-t", str(transport_id), "shell", "am", "broadcast", "--user", "current",
                 "-n", f"{COMPANION_PACKAGE}/.IndicatorReceiver", "-a", f"{COMPANION_PACKAGE}.{action}",
                 "--es", "session", session)
    result = re.search(r"Broadcast completed: result=(-?\d+)", output)
    code = int(result[1]) if result else 0
    if code == 1:
        return {"indicator": "stopped" if operation == "stop" else "visible", "session": session}
    if code == 2:
        raise AdbError("Open Agent Activity on the phone and enable the activity indicator.")
    if code == 3:
        raise AdbError("Allow Agent Activity notifications on the phone and check its notification channel.")
    raise AdbError("The activity indicator did not respond. Install and open Agent Activity on the current Android user.")


def inspect_screen(binary, transport_id):
    xml = capture_hierarchy(binary, transport_id)
    if not xml.startswith("<"):
        # Android can briefly return an empty hierarchy during a window transition.
        time.sleep(0.6)
        xml = capture_hierarchy(binary, transport_id)
    return parse_screen(xml)


def capture_hierarchy(binary, transport_id):
    prefix = [binary, "-t", str(transport_id)]
    path = f"/data/local/tmp/android-adb-{secrets.token_hex(8)}.xml"
    try:
        status = capture([*prefix, "shell", "uiautomator", "dump", path], timeout=16)
        if status.startswith("ERROR"):
            raise AdbError("Android could not read the current screen. Let animations finish or use a screenshot.")
        return capture([*prefix, "exec-out", "cat", path])
    finally:
        try:
            capture([*prefix, "shell", "rm", "-f", path], timeout=4)
        except (AdbError, OSError):
            pass


def parse_screen(xml):
    if len(xml) > 5_000_000 or "<!DOCTYPE" in xml:
        raise AdbError("Android returned an unsupported UI hierarchy. Use a screenshot to inspect the screen.")
    try:
        root = ElementTree.fromstring(xml)
    except ElementTree.ParseError as error:
        raise AdbError("Android returned no readable UI hierarchy. Unlock the phone or use a screenshot.") from error
    if root.tag != "hierarchy":
        raise AdbError("Android returned an unexpected UI hierarchy.")

    elements = []
    packages = set()
    grouped_targets = set()
    password_field = False
    stack = [(node, None) for node in reversed(list(root))]
    while stack:
        node, ancestor = stack.pop()
        if node.get("password") == "true":
            password_field = True
            continue
        attributes = node.attrib
        package = attributes.get("package", "")
        if package:
            packages.add(package)
        label = attributes.get("text", "")
        description = attributes.get("content-desc", "")
        clickable = attributes.get("clickable") == "true"
        scrollable = attributes.get("scrollable") == "true"
        enabled = attributes.get("enabled") == "true"
        bounds = BOUNDS.fullmatch(attributes.get("bounds", ""))
        box = tuple(map(int, bounds.groups())) if bounds else None
        if box and (box[0] >= box[2] or box[1] >= box[3]):
            box = None
        if clickable:
            if enabled and box and ancestor:
                grouped_targets.add(ancestor[0])
            ancestor = (id(node), box) if enabled and box else None
        stack.extend((child, ancestor) for child in reversed(list(node)))
        if not box or not (label or description or clickable or scrollable):
            continue
        target = None
        if enabled and ancestor:
            target_id, parent = ancestor
            if parent[0] <= box[0] and parent[1] <= box[1] and parent[2] >= box[2] and parent[3] >= box[3]:
                target = {"id": target_id, "center": center_of(parent)}
        elements.append({"package": package, "id": attributes.get("resource-id", ""), "text": label,
                         "description": description, "center": center_of(box), "target": target,
                         "clickable": clickable, "scrollable": scrollable, "enabled": enabled})
    for element in elements:
        if element["target"] and not element["clickable"] and element["target"]["id"] in grouped_targets:
            element["target"] = None
    return {"packages": sorted(packages), "elements": elements, "password_field": password_field}


def center_of(box):
    left, top, right, bottom = box
    return [(left + right) // 2, (top + bottom) // 2]


def tap_element(binary, transport_id, screen_items, resource_id, label, *,
                screen_only=False, approval=None, scope=None, password_field=False, screen_packages=()):
    matches = {item["target"]["id"]: item for item in screen_items if item["target"] and (
        item["id"] == resource_id if resource_id else label in (item["text"], item["description"])
    )}
    if len(matches) != 1:
        raise AdbError(f"Found {len(matches)} enabled, clickable matches. Inspect the current screen and refine the selection.")
    selected = next(iter(matches.values()))
    decision = review_tap(screen_items, selected, [resource_id, label], scope, password_field, screen_packages)
    if screen_only:
        return decision
    if decision["decision"] == "manual":
        raise AdbError(decision["reason"])
    if approval is not None and approval != decision.get("approval"):
        raise AdbError("The review code does not match the current phone and screen. Review the action again.")
    if decision["decision"] == "review" and approval is None:
        raise AdbError(decision["reason"] + " Use tap-node --review to inspect the decision and get its review code.")
    x, y = selected["target"]["center"]
    adb(binary, "-t", str(transport_id), "shell", "input", "tap", str(x), str(y))
    return {"tapped": [x, y]}
