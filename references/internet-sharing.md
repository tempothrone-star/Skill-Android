# Host the public SSH relay on your PC

The PC runs a dedicated OpenSSH relay. The bridge near the phone opens a reverse tunnel to it. Hermes reaches that bridge through a separate authenticated relay connection and verifies the bridge's own SSH key inside the tunnel. Android ADB stays on the bridge's local network or USB link. [OpenSSH forwarding](https://man.openbsd.org/ssh) · [Android debugging transports](https://developer.android.com/tools/adb)

```text
Agent → SSH relay on your PC ← outbound reverse SSH from bridge near Android
Agent → independently pinned SSH through those tunnels → bridge → local ADB → Android
```

If the relay PC can already reach the phone by local ADB, the relay and bridge may run on that PC as separate SSH instances. If the phone is elsewhere, run a bridge computer beside it. Android 11+ phones can use built-in Wireless debugging on trusted Wi-Fi. Use USB on older Android, or an already-authorized local wireless ADB connection on a trusted network. The companion requires Android 7+ for the verified remote-sharing window. A stock phone on cellular alone still needs an authorized ADB host within reach of a data cable. [Android USB and Wi-Fi setup](https://developer.android.com/tools/adb)

## Set up the relay and origin

1. On the bridge near the phone, complete [device enrollment and the restricted OpenSSH account](secure-sharing.md#set-up-the-bridge-near-the-phone). Run its dedicated origin SSH listener on loopback, for example `127.0.0.1:2224`, and keep the forced command scoped to one enrolled device. Check the phone locally before testing the relay.
2. On the relay PC, install OpenSSH Server. Use [`assets/relay-sshd_config.example`](../assets/relay-sshd_config.example) as the configuration for a **separate SSH instance**. Make two dedicated non-admin accounts, `adb-origin` and `adb-agent`, and give each its own Ed25519 public key in `authorized_keys`. Prefix the origin key with `restrict,port-forwarding,permitlisten="127.0.0.1:22422"`. Prefix the agent key with `restrict,port-forwarding,permitopen="127.0.0.1:22422"`. Keep password and interactive authentication disabled. `MaxSessions 0` prevents shells and SFTP. The only reverse listener is the assigned loopback port. [OpenSSH server options](https://man.openbsd.org/sshd_config) · [Authorized key restrictions](https://man.openbsd.org/sshd#AUTHORIZED_KEYS_FILE_FORMAT)
3. Validate the dedicated configuration with `sshd -t -f PATH_TO_RELAY_CONFIG`, then run it on loopback for testing. For the internet test, choose the relay PC's intended network interface, enable the chosen SSH TCP port in its firewall, and configure any needed router mapping for **that SSH port only**. The public PC needs a reachable address. Carrier NAT, ISP filtering, or a router you can't configure can block inbound access. If the PC has only carrier NAT and cannot obtain a reachable IPv6 address or public IPv4, this relay needs a different internet-reachable host. Keep the bridge's SSH port and all ADB ports local.
4. Copy the relay's Ed25519 **host public key** to both endpoints. Check its SHA-256 fingerprint with the relay owner through a separate trusted channel. Repeat independently for the origin bridge's key on the agent, since there are two distinct SSH hosts. Keep all private keys on their respective computers.

## Start the two encrypted tunnel legs

On the bridge, create `relay-origin.json`. Set `host` to your relay's public DNS name or IP, `port` to its SSH listener, `user` to `adb-origin`, and the three key settings to this leg's private identity, verified relay host `.pub` file, and verified fingerprint. Add `"relay_slot": 22422` and `"origin_ssh_port": 2224`.

On the agent PC, create `relay-agent.json` with its own restricted identity and `user` set to `adb-agent`. The relay host, relay fingerprint, and `relay_slot` match the bridge's config. Set `"local_port": 22322`. Use absolute paths for key files. The relay helper accepts only numeric ports and uses fixed loopback endpoints for both legs.

```sh
# On the bridge near the phone. Keep the process running.
python3 scripts/relay_tunnel.py origin --config /absolute/relay-origin.json

# On the agent PC, on Wi-Fi or another internet connection. Keep it running.
python3 scripts/relay_tunnel.py client --config /absolute/relay-agent.json
```

In the agent's existing bridge config, set `host` to `127.0.0.1`, `port` to `22322`, and `device_alias` to the one assigned to this key. Keep its credentials and host pin for the **origin bridge**. Use `py -3` on Windows if needed.

On Android, open Agent Activity 1.5 or later, enable the indicator, choose a sharing timer, and tap **Wait for connection**. On the agent PC run `remote_bridge.py client --config PATH pair`. Compare its code with **Review connection** on the phone and approve only when both match. The timer starts on approval. Run `check`, then `inspect` of a screen the owner is willing to share. Switch off remote access and verify that the next `check` is denied.

If a tunnel disconnects, reopen the affected SSH leg. An already approved phone timer remains valid for its original request until the countdown ends or the owner revokes it. After a failed action, inspect the phone before deciding whether to retry. Keep an internet test distinct from a loopback test. A successful loopback test does not verify public DNS, router mapping, or firewall reachability.
