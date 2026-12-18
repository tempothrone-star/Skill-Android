"""Classify a selected Android UI action before executing it."""

import hashlib
import json
import re
import unicodedata


SYSTEM_APPROVAL_UI = re.compile(r"(?:^|\.)(?:permissioncontroller|packageinstaller)(?:\.|$)")
PROTECTED_ACTION = re.compile(
    r"\b(?:factory (?:data )?reset|erase all (?:data|content)|disable play protect|"
    r"(?:enable|allow|revoke) (?:usb|wireless) debugging|unlock bootloader|"
    r"(?:approve|trust) (?:this )?(?:computer|device)|biometric prompt|"
    r"keyguard|pin entry|password entry)\b"
)
CONSEQUENTIAL_ACTION = re.compile(
    r"\b(?:send|post|publish|invite|submit|upload|report|delete|erase|remove|uninstall|"
    r"overwrite|replace|clear (?:data|storage|history)|reset|format|confirm|"
    r"pay|purchase|buy|checkout|place order|transfer(?: money)?|"
    r"enable|disable|turn on|turn off|grant access|revoke access|switch account|sign out|shut down)\b"
)
DISMISSAL = {"back", "cancel", "close", "dismiss", "navigate up"}
AMBIGUOUS_CONFIRMATION = {"accept", "allow", "continue", "done", "finish", "next", "ok", "proceed", "yes"}
CONSEQUENTIAL_SCREEN = re.compile(r"\b(?:order total|review (?:your )?(?:order|payment|transfer)|"
                                   r"you (?:will|are about to) (?:send|delete|pay|purchase)|"
                                   r"this action cannot be undone)\b")
GENERIC_ID = re.compile(r"(?:button|btn|action|positive|negative|ok|continue)(?: [0-9]+|[0-9]+)?\Z")


def normalize(text):
    value = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", unicodedata.normalize("NFKC", text)).casefold()
    return " ".join(re.findall(r"[^\W_]+", value))


def review_tap(items, selection, matched, scope, password_field, screen_packages=()):
    """Return a decision and, when needed, a fingerprint of the reviewed screen."""
    target = selection["target"]
    related = [item for item in items if item["target"] and item["target"]["id"] == target["id"]]
    package = selection["package"]
    labels = [normalize(value) for item in related for value in (item["text"], item["description"]) if value]
    ids = [normalize(item["id"].rsplit("/", 1)[-1]) for item in related if item["id"]]
    evidence = " ".join(labels + ids)
    dismissal = bool(labels or ids) and all(value in DISMISSAL for value in (labels or ids))

    if package == "com.skillandroid.indicator" and (set(ids).intersection({"remote sharing", "remote review"}) or
            set(labels).intersection({"allow for 15 minutes", "approve connection", "wait for connection"})):
        return {"decision": "manual", "reason": "Authorize or revoke the remote sharing window on the phone."}

    packages = set(screen_packages) | {item["package"] for item in items}
    if any(SYSTEM_APPROVAL_UI.search(name) for name in packages) or "com.lbe.security.miui" in packages:
        return {"decision": "manual", "reason": "Complete the Android permission or package approval on the phone."}
    if PROTECTED_ACTION.search(evidence) or (password_field and not dismissal):
        return {"decision": "manual", "reason": "Complete the protected Android action on the phone."}

    screen_labels = " ".join(normalize(item["text"]) for item in items if item["package"] == package and item["text"])
    review_screen = AMBIGUOUS_CONFIRMATION.intersection(labels) and CONSEQUENTIAL_SCREEN.search(screen_labels)
    if CONSEQUENTIAL_ACTION.search(evidence) or review_screen:
        reason = "Review the destination and effect with the user before doing this action."
    elif not (labels or any(value and not GENERIC_ID.fullmatch(value) for value in ids)):
        reason = "The control has no clear label or resource ID. Confirm its effect from the current screen."
    else:
        return {"decision": "allow", "reason": "The selected control has a clear label or resource ID and no matching review rule."}

    # Bind review to the selected phone, action, and visible context in the same app.
    visible = [[item[key] for key in ("id", "text", "description", "enabled")]
               for item in items if item["package"] == package]
    record = [scope, package, matched, target["center"], visible]
    encoded = json.dumps(record, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return {"decision": "review", "reason": reason, "approval": hashlib.sha256(encoded).hexdigest()[:24]}
