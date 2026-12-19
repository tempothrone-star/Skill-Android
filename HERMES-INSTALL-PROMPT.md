# Install Android ADB in Hermes

Copy the text below into the Hermes chat that should use the skill.

```text
Install the complete android-adb skill from https://github.com/tempothrone-star/Skill-Android.git for my active Hermes Agent profile.

1. Find the active profile's skills directory. Use its HERMES_HOME when configured. For the default profile, use ~/.hermes/skills. Clone the project into the android-adb directory there, keeping SKILL.md, scripts, references, and companion together. For a clean existing checkout of this repository, update with git pull --ff-only. If I have a manual install or local edits, stage the fresh copy and keep a dated backup outside the scanned skills directory before replacing it.
2. Use skill_view(name="android-adb") to verify Hermes loads the intended copy and can see references, scripts/android_adb.py, scripts/app_bridge.py, scripts/anydesk_setup.py, scripts/anydesk_help.py, and scripts/download_companion.py. If the command is missing from the current session, tell me to run /reload skills. The command to use afterward is /android-adb.
3. Use the installed skill's download_companion.py helper to fetch and verify the signed Agent Activity APK from GitHub Releases. Send me the verified file when this chat supports attachments, and include the direct release download. Tell me to open the APK on my phone, then open Agent Activity, enable Show activity indicator, and allow notifications if asked.
4. When I ask to connect a phone, run the skill's doctor on the computer that can reach it and use troubleshoot for unclear failures. Guide me through Android's Wireless debugging pairing or USB approval on the phone. Use a private ADB bridge when the Hermes terminal cannot reach the phone directly, and follow the skill's device guardrails for automation.
5. If I ask to keep ADB off, use references/app-sharing.md and help me approve an app-sharing invitation in Agent Activity. If I ask to restore wireless ADB after the PC restarts, use references/reconnect.md under the already-paired host account. For attended AnyDesk help, use references/anydesk.md. If a client is missing, use anydesk_setup.py plan and references/anydesk-setup.md for the official platform setup. Run anydesk_help.py doctor --request PATH on the helper's desktop, or review --offline --request PATH from a hosted session. Send a connection request only after I confirm the exact phone ID.

Report the installed path, whether Hermes loaded the skill, and whether the APK download was verified.
```

[Hermes skills and reload behavior](https://hermesagent.com/docs/user-guide/features/skills)
