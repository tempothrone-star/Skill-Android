# Share a phone through a verified SSH bridge

Use this when Hermes or OpenClaw runs away from the phone. The phone owner chooses a 1–60 minute timer and approves the matching connection code in **Agent Activity → Allow remote access**. One restricted OpenSSH key can reach one previously enrolled phone. The bridge uses the phone's existing Android ADB pairing or approved USB connection. The phone stays unlocked and awake, and Agent Activity shows a notification when the bridge reads or acts on the screen.

For a public address that an authorized PC can reach over ordinary Wi-Fi, [host the OpenSSH relay on your PC](internet-sharing.md). The client verifies the relay and the original bridge separately.

```text
Hermes or OpenClaw → private VPN + pinned SSH → nearby bridge → Android ADB → phone
```

The bridge runs on a trusted Linux or macOS computer with Python, OpenSSH Server, and working ADB. The agent can run on Windows, macOS, or Linux with Python 3.9+ and a current OpenSSH client, or use one of those hosts as its terminal backend. Agent Activity installs on Android 5+. Verified sharing requires Android 7+ for notification checks. Modern Wireless debugging on phones requires Android 11+ and trusted Wi-Fi. Use USB at the bridge when the phone has only cellular service. Internet on both ends may come from Wi-Fi, Ethernet, 4G/5G, or Bluetooth tethering. A private overlay with a relay can handle many NAT and carrier networks. Offline networks, captive portals, and policies that block the chosen overlay or relay can prevent connection. [Android Wireless debugging](https://developer.android.com/tools/adb#connect-to-a-device-over-wi-fi) · [Tailscale connections and relay fallback](https://tailscale.com/docs/reference/connection-types)

## Set up the bridge near the phone

1. Use the [host setup](setup.md) to pair the bridge with the user's phone. Run the helper as a dedicated non-admin bridge account with access to the selected device. Enroll the phone in an absolute state directory for that account and run `resolve` under the same account. Keep bridge files outside directories writable by remote users. Use the full paths from this installation when setting up SSH.
2. Join the bridge and agent host to the same private VPN. Scope VPN access to the intended agent host and the bridge SSH port. Run regular OpenSSH Server reachable only on the private VPN address or through a firewall rule scoped to the agent's VPN address. Keep ports for ADB and the ADB server off exposed interfaces. When using Tailscale as the network, use regular OpenSSH rather than Tailscale SSH for this feature, so `authorized_keys` restrictions apply. [OpenSSH server options](https://man.openbsd.org/sshd_config) · [SSH over Tailscale](https://tailscale.com/docs/reference/ssh-over-tailscale)
3. On the agent host generate a distinct Ed25519 client key with `ssh-keygen -t ed25519 -f PATH`. Keep the private file there. Load a passphrase-protected key into the agent host's local SSH agent if needed. Give only the `.pub` file to the bridge owner. The bridge owner verifies the intended client and installs one restricted `authorized_keys` entry under the dedicated account. Substitute actual absolute paths and public key material. Every key for this dedicated account should have the same forced-command restrictions.

```text
restrict,command="/absolute/python3 /absolute/Skill-Android/scripts/remote_bridge.py serve --state-dir /absolute/private-state --adb /absolute/adb --alias my-phone" ssh-ed25519 CLIENT_PUBLIC_KEY
```

Keep `restrict` on the key. It disables forwarding, agent forwarding, and PTY allocation. The forced command accepts only the bridge's protocol and uses a fixed phone alias. The default profile permits screen inspection and screenshots during the opt-in window. For routine UI navigation, add `--tap-package com.example.authorizedapp` inside the forced command for each approved app. The bridge uses exact resource IDs and applies the skill guardrails. Protected prompts, account or security changes, and consequential actions remain with the phone owner. Use a dedicated account, key-based login, and disabled password/keyboard-interactive authentication for that account. [OpenSSH authorized key restrictions](https://man.openbsd.org/sshd#AUTHORIZED_KEYS_FILE_FORMAT)

## Verify the bridge and connect

Obtain the bridge's **SSH host public key**, commonly `/etc/ssh/ssh_host_ed25519_key.pub`, from the bridge owner. Save it on the agent host. Have the owner read the expected SHA-256 fingerprint from `ssh-keygen -l -E sha256 -f /etc/ssh/ssh_host_ed25519_key.pub` over a separate trusted channel. Never accept a fingerprint sent only by the network endpoint being verified. Verify that the network address and owner match the bridge you intended to use. The client checks the copied public key against the verified fingerprint before dialing and requires OpenSSH to authenticate that same pinned key on every connection. Use the same process for key rotation. [OpenSSH host-key checking](https://man.openbsd.org/ssh_config#StrictHostKeyChecking)

Save the client settings and verified public key privately on the agent host. Use absolute paths. Windows JSON paths can use forward slashes, such as `C:/Users/Me/.ssh/phone-bridge`.

```json
{
  "host": "100.90.12.34",
  "port": 22,
  "user": "androidbridge",
  "device_alias": "my-phone",
  "identity_file": "/absolute/agent-private-key",
  "host_key_file": "/absolute/verified-bridge-host-key.pub",
  "fingerprint": "SHA256:REPLACE_WITH_THE_INDEPENDENTLY_VERIFIED_FINGERPRINT"
}
```

Update the skill on both hosts and install Agent Activity 1.5 or later. Enable activity notifications, scroll to **Share over a verified bridge**, turn on **Allow remote access**, enter a duration and tap **Wait for connection**. On the agent host, start `pair`. Tell the owner the returned `device_alias` and eight-character `verification_code`. On the phone, open **Review connection** and approve only when the code and alias match. Then open the app or screen the agent needs to inspect. Use `py -3` on Windows.

```sh
python3 scripts/remote_bridge.py client --config /absolute/bridge.json pair
python3 scripts/remote_bridge.py client --config /absolute/bridge.json check
python3 scripts/remote_bridge.py client --config /absolute/bridge.json inspect
python3 scripts/remote_bridge.py client --config /absolute/bridge.json screenshot --out current-screen.png
python3 scripts/remote_bridge.py client --config /absolute/bridge.json tap --id com.example.authorizedapp:id/open_details
```

The server checks the expected alias against the key's enrolled device and resolves its saved identity. Every action requires an authenticated SSH transport, the approved proof, an unlocked phone, and notification permission. The proof stays in a private `.session` file beside the client configuration. Keep that directory private and outside shared folders. If the `pair` response is lost, `pair --retry` resends the same proof. A fresh `pair` starts a new proof. Stop the previous window on the phone before starting a new one. Raw ADB and interactive shell commands are outside the bridge protocol.

## Phone-side controls and SSH key verification

- Agent Activity 1.7 shows **Remote access is on** for the whole approved window. The notification counts down and has a **Stop sharing** button. **Recent bridge activity** shows the time and kind of up to 50 requests that passed the phone’s permission check. The list excludes screen content and resets when the owner starts a new window.
- For an entry that should bind phone approval to the actual SSH client key, enable `ExposeAuthInfo yes` on the dedicated origin OpenSSH account, then include `--client-fingerprint SHA256:...` in that key’s forced command. Use the fingerprint from `ssh-keygen -l -E sha256 -f client_key.pub`. Leave user-controlled SSH environment settings disabled for this account. The server checks the configured fingerprint against the Ed25519 key OpenSSH authenticated, and Agent Activity 1.7 requires the same fingerprint for the approved proof on every request. The forwarding relay has its own keys and is separate from the origin account. [OpenSSH authentication information](https://man.openbsd.org/sshd_config#ExposeAuthInfo)

```text
restrict,command="/absolute/python3 /absolute/Skill-Android/scripts/remote_bridge.py serve --state-dir /absolute/private-state --adb /absolute/adb --alias my-phone --client-fingerprint SHA256:CLIENT_KEY_FINGERPRINT" ssh-ed25519 CLIENT_PUBLIC_KEY
```

When configured, `pair` returns the verified `client_fingerprint`. Compare the full fingerprint with the intended agent’s fingerprint through a trusted channel, and compare the value displayed in **Review connection** on the phone. An origin without the option can continue using proof-based approval. Configuring key binding requires the 1.7 phone app and an OpenSSH origin configured to expose the authenticated key.

## Faster, smaller, and auditable requests

These are optional. The default behavior above is unchanged.

**Reuse one SSH connection (macOS and Linux agent hosts).** Every request normally opens a new SSH connection. On a slow 4G or Bluetooth uplink that handshake dominates. Add `"multiplex": true` to the client config to keep one authenticated connection open between requests, and optionally `"multiplex_seconds": 120` (10 to 600) for how long it stays open when idle.

```json
{ "host": "100.90.12.34", "user": "androidbridge", "device_alias": "my-phone", "multiplex": true, "multiplex_seconds": 120 }
```

- The shared connection is authenticated once with the same pinned host key and restricted key. Its control socket lives in a private `0700` folder, and its name is bound to the host, account, pinned fingerprint and client key, so a rotated key never reuses an old connection.
- Every request still needs the phone-side approval, an unlocked phone and an active sharing window. Turning off remote access in Agent Activity takes effect immediately.
- **To revoke access immediately, stop sharing on Android.** Removing an `authorized_keys` entry blocks new SSH connections. An existing shared connection can still be used while active because the SSH setting expires only after the connection goes idle. Run `client --config CONFIG disconnect` on the agent host to close it, or close the authenticated SSH connection on the bridge.
- A stale shared connection is dropped and retried once, only for `check`, `inspect` and `screenshot`. A `tap` or `pair` is never repeated automatically.
- Windows OpenSSH cannot share connections, so the setting is ignored there.

**Smaller screenshots.** `screenshot --out FILE --max-width 720 --format jpeg` asks the bridge to downscale and re-encode before sending. JPEG is typically many times smaller than PNG for UI screens. This needs [Pillow](https://pypi.org/project/pillow/) on the bridge (`python3 -m pip install pillow`); without it the bridge returns the full PNG and says so. `--max-width` accepts 160 to 4096 and never upscales. Use `.png` or `.jpg` as the file name to match `--format`; the response reports the format actually returned.

**Audit log.** The bridge appends one JSON line per request to `bridge-audit.log` in its private state directory (mode `0600` on macOS and Linux, rotated at about 512 KiB to `bridge-audit.log.1`). Entries record the time, action, device alias, tap target, screenshot options and a fixed outcome such as `denied` or `unavailable`. Keep both files private. The bridge can still handle requests if it cannot write the audit log. The bridge owner reviews the current log with:

```sh
python3 scripts/remote_bridge.py audit --state-dir /absolute/private-state --tail 50
```

## Recover or revoke

- **SSH cannot connect.** Run `tailscale status` or the equivalent on both endpoints. Verify the VPN route and firewall grant. The [troubleshooter](troubleshooting.md) can check ADB locally on the bridge. Use `client check` as the end-to-end check for a restricted SSH key.
- **Host key or client key rejected.** Compare the Ed25519 host fingerprint with the bridge owner. Check the dedicated account, key file permissions, and its restricted `authorized_keys` line. Keep strict host verification enabled.
- **Phone approval expired or the phone locked.** Wake and unlock it in person. Check the companion switch and allow a new window when ready. If Android kills the app process, the window closes. The phone owner can turn the switch off at any time to stop new requests.
- **Revoke the client.** Turn off remote access on the phone, remove that client's entry from `authorized_keys`, and remove its private-network access. If `multiplex` was on, close the existing SSH connection as well. Check the phone state for any in-flight command. To revoke the separate ADB trust, use Android's debugging settings. [ADB revocation](setup.md)
