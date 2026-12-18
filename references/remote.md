# ADB over mobile data or Bluetooth tethering

For a client that receives only restricted phone actions through verified SSH and requires the owner's in-app opt-in, use [verified SSH sharing](secure-sharing.md).

The supported wireless pairing menu needs a trusted Wi-Fi connection on the phone. A SIM IP, a VPN app on the phone, and Bluetooth device pairing do not activate the built-in Android Wireless debugging listener. A stock phone running on mobile data alone still needs a trusted nearby ADB host using USB. [Android ADB documentation](https://developer.android.com/tools/adb#connect-to-a-device-over-wi-fi)

## Connect over 4G or 5G without Wi-Fi

```text
Hermes or OpenClaw ── private VPN + SSH over internet ── ADB bridge ── USB ── Android
                                                        │
                                            4G/5G modem or tether
```

1. Put a trusted computer beside the Android device. A Windows, Mac, or Linux computer with supported Platform-Tools works. Plug the phone into it with a USB data cable, authorize USB debugging on the phone, and confirm `adb devices -l` on the bridge. Enroll the verified phone with the helper on that bridge. [Host and phone setup](setup.md)
2. Give the bridge internet through a 4G/5G modem, a cellular router, or tethering. For one-SIM setups on a compatible Windows or Linux host, try the target phone's USB tethering while it stays connected for USB debugging. Run `adb devices -l` again after enabling tethering, since phones can reconfigure the visible USB interface. If ADB disappears, disable USB tethering and try Bluetooth tethering for the bridge's internet, a separate modem, or a second phone's hotspot. On macOS use a supported cellular router, modem, or separate hotspot. [Android tethering options](https://support.google.com/pixelphone/answer/2812516)
3. Put both the bridge and the agent's execution host on the same private overlay, for example Tailscale. Restrict access to the owner's agent host and bridge. Run a normal OpenSSH server on the bridge with its listening scope or firewall limited to the private VPN and the permitted source. Use key-based authentication as a dedicated non-admin user with access to that phone. Verify the bridge's SSH host key before trusting it. Use the same bridge user for the initial USB authorization and later ADB calls. Keep the Android debug port and ADB server socket local. [Tailscale setup](https://tailscale.com/docs/how-to/quickstart) · [Windows OpenSSH](https://learn.microsoft.com/windows-server/administration/openssh/openssh_install_firstuse) · [macOS Remote Login](https://support.apple.com/guide/mac-help/allow-a-remote-computer-to-access-your-mac-mchlp1066/mac)
4. On the agent machine, configure an OpenSSH alias `android-host` for the bridge's private name and authorized account. Set `StrictHostKeyChecking yes` after verifying the host key and adding it to the account's `known_hosts`. Add the verified Platform-Tools location to the bridge account's non-interactive SSH `PATH`. From the skill folder on the agent host, test the route and phone state with `python3 scripts/android_adb.py bridge-check android-host`. On Windows use `py -3`. The helper uses the existing SSH route and prints counts by ADB state.
5. Use the private terminal on the bridge to run the skill's `resolve` and requested commands. Keep the bridge powered and able to access USB. Test again with Wi-Fi off on the intended cellular uplink. If SSH fails, check that both VPN peers are online and access is allowed. If SSH works but the report shows no authorized device, fix the USB connection on the bridge.

If both the phone and the ADB computer are in the same place and Wi-Fi is acceptable, both can join a **separate** 4G/5G router or another phone's hotspot. Wireless ADB then uses its local Wi-Fi while the hotspot provides internet. Some hotspots isolate connected clients. Use USB or a different trusted access point if the computer cannot reach the phone's connection port.

## Use Bluetooth for the bridge's internet

Use the phone as a Bluetooth Personal Area Network (PAN) hotspot to put the nearby bridge online over the phone's SIM. Keep a USB cable between that computer and the Android device for the actual debugging connection.

1. Pair the phone and nearby computer in their Bluetooth settings. On the phone, enable mobile data and **Settings → Network & internet → Hotspot & tethering → Bluetooth tethering**.
2. On Windows 11, open **Bluetooth & devices → Devices**, expand the paired phone, and select **Join** beside **Personal Area Network (PAN)**, then **Access Point**. On Linux, use your Bluetooth/network settings to join the phone as a network access point if the adapter and Bluetooth stack offer PAN. If the PAN option is missing, use a modem, cellular router, or compatible USB tethering. Google documents that Android Bluetooth tethering is unavailable on macOS Monterey and newer. [Windows Bluetooth PAN](https://support.microsoft.com/en-gb/windows/hardware/bluetooth/connect-to-a-bluetooth-network-in-windows) · [Android tethering support](https://support.google.com/pixelphone/answer/2812516)
3. Verify that the bridge's private VPN remains online with Wi-Fi disabled and that its `adb devices -l` still shows the cable-connected phone. Run `bridge-check` again from the agent. Keep the Bluetooth devices in range. A slow PAN link is more suitable for occasional commands and screenshots than for mirroring.

This uses Bluetooth for IP networking and Android's standard USB debugging for device control. If Bluetooth is the only link and no nearby computer has a working authorized ADB transport, there is no stock-Android Bluetooth-only ADB route in this skill.
