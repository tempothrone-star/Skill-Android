# Reach the Android bridge from a Wi-Fi PC over the internet

Use a public hostname protected by **Cloudflare Tunnel and Cloudflare Access**. The tunnel connects outbound from the trusted ADB bridge computer near the phone. On the distant PC, `cloudflared` exposes the tunnel at a loopback-only port. The skill still uses SSH to authenticate the original bridge's pinned Ed25519 host key and the agent's restricted client key. Android's wireless debugging remains local between the phone and the nearby bridge. [Cloudflare client-side SSH](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/use-cases/ssh/ssh-cloudflared-authentication/) · [Outbound tunnel](https://developers.cloudflare.com/tunnel/)

```text
Wi-Fi PC running Hermes → Cloudflare Access → outbound tunnel → restricted SSH on bridge
                                                                  │
                                                      local wireless ADB to Android
```

The two computers need internet access. Wi-Fi, Ethernet, and cellular connections can be mixed. The phone and the bridge still need a working local ADB connection. A second SIM is only relevant when specifically testing two separate cellular uplinks. [Android Wireless debugging](https://developer.android.com/tools/adb#connect-to-a-device-over-wi-fi)

## Set up the public hostname

1. On the nearby bridge, [enroll your phone and set up the dedicated OpenSSH account](secure-sharing.md#set-up-the-bridge-near-the-phone). Use the restricted `authorized_keys` entry for this agent and its fixed phone alias. For this tunnel route, bind the dedicated OpenSSH listener to `127.0.0.1` on the bridge and point the local Cloudflare connector at that address. Keep ADB on the local phone network. Access should use the bridge's dedicated SSH listener, since the restricted key and phone approval are enforced there.
2. In the owner’s Cloudflare account, choose a subdomain of a domain already managed in Cloudflare, such as `android-bridge.example.com`. Create a self-hosted Cloudflare Access application for that exact hostname and allow only the intended sign-in identity. Create a named Cloudflare Tunnel on the nearby bridge and add a published SSH route for the hostname to `127.0.0.1:22`, or use the dedicated SSH port configured on the bridge. Default-deny Access applies to identities outside the allow policy. This uses outbound connections, so the bridge needs no inbound router port forwarding. [Cloudflare SSH setup](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/use-cases/ssh/ssh-cloudflared-authentication/)
3. On the remote PC, install `cloudflared`. Start its Access listener in a terminal and leave it running. Substitute your public hostname. Access opens a browser for the authorized user to sign in when needed. [Cloudflare Access TCP command](https://developers.cloudflare.com/cloudflare-one/access-controls/cli-commands/#access-tcp)

```sh
cloudflared access tcp --hostname android-bridge.example.com --url 127.0.0.1:22322
```

4. Use the [verified SSH client configuration](secure-sharing.md#verify-the-bridge-and-connect) on the remote PC. Set `host` to `127.0.0.1` and `port` to `22322`. Keep the original bridge's independently verified host public key and fingerprint in `host_key_file` and `fingerprint`. Keep the matching restricted client identity in `identity_file`. The public DNS name belongs in the `cloudflared` command. The SSH client connects through the local listener.
5. On the phone, turn on **Allow remote access** in Agent Activity. From the skill directory on the remote PC, use `python3 scripts/remote_bridge.py client --config /absolute/bridge.json check`, then `inspect` on a screen the phone owner is willing to share. Use `py -3` on Windows. Verify that switching off the phone's remote sharing causes the next `check` to be denied.

If the client reports an SSH host-key mismatch, compare the original bridge's host key with the owner. If Access repeatedly requests sign-in, check the public hostname's exact Access policy and session. If SSH works but the agent cannot reach the phone, run `troubleshoot` on the bridge to isolate the ADB leg. For a domain-free private option, use the VPN route in [verified SSH sharing](secure-sharing.md).
