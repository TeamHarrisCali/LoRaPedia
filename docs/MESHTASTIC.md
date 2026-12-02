# Setting up the Meshtastic radio

LoRaPedia talks to a normal Meshtastic device. You do not need special firmware. This guide covers flashing,
configuring, and connecting it. For anything about Meshtastic itself, the
[official documentation](https://meshtastic.org/docs/) is the authority; this page reflects it at the time of
writing and may drift.

## 1. Flash the firmware

1. Open the [Meshtastic web flasher](https://flasher.meshtastic.org) in Chrome or Edge (they can talk to USB
   devices; Firefox and Safari cannot).
2. Plug the device in with a **data** USB cable. If the browser cannot see the device, try another cable: many
   are charge-only.
3. Pick your device model and the latest stable firmware, and follow the prompts.

A device that already runs current Meshtastic firmware can skip this.

## 2. Configure it

Use the Meshtastic phone app, the web client, or the CLI. The settings that matter:

| Setting | Why |
|---|---|
| **LoRa region** | **Required.** The radio will not transmit until you set the region for your country. |
| **Device name** | A short, memorable name such as `WIKI`. It is what people will message. |
| **Channel** | Use the same channel settings (name and key) as the rest of your mesh, or people will not be able to reach it. |
| **Role** | `CLIENT` is fine. Router-type roles change how the radio relays and broadcasts and belong on well-placed relay nodes only. |
| **WiFi** *(optional)* | Only if you want to connect over the network instead of USB. Enable it and note the IP address. |

A radio dedicated to LoRaPedia is best. Do not also pair a phone app to it over Bluetooth while LoRaPedia is
using it; only one program should talk to the radio at a time.

You can also read, and change, most of these settings from LoRaPedia itself: **Radio → Radio settings** shows the radio's own
configuration (device including the role, position, power, display, LoRa, Bluetooth, and a few modules such as telemetry and
neighbour info). **Reading is always on; changing is off until you switch it on** in Settings (the box "Allow me to change the radio's
settings"), because a wrong region or LoRa setting can be illegal or cut the radio off from your mesh. Every change is checked against
the radio's own definitions, shows a warning for the risky ones, and is preceded by a saved copy you can restore. The radio restarts
after a change and LoRaPedia reconnects by itself. The same page sets the radio's name and a fixed position. Wi-Fi passwords, the radio's
keys, MQTT credentials and the Bluetooth PIN are never shown, saved or written there; channels are not edited there either.

## 3. Connect it to LoRaPedia

### USB (the usual way)

1. Plug the radio into the computer that runs LoRaPedia.
2. **Linux:** your user needs permission to use serial ports. Add yourself to the right group, then log out and
   back in:
   ```bash
   sudo usermod -aG dialout $USER     # Debian/Ubuntu/Raspberry Pi OS
   sudo usermod -aG uucp $USER        # Arch
   ```
   If the port is "busy", ModemManager may have grabbed it: `sudo systemctl stop ModemManager`.
3. In LoRaPedia open **Radio**, choose **Automatic (USB)**, press **Connect**. If you have several radios,
   choose **USB, choose the port** and pick one (typically `/dev/ttyACM0` or `/dev/ttyUSB0`).

You should see the device's name and node ID appear, and the status dot in the top bar turn teal. If the radio is unplugged or resets,
LoRaPedia notices and reconnects on its own (with a growing pause between tries); in **Automatic (USB)** mode it also picks up a radio
that is plugged in later. If it cannot connect, the Radio page says why and what to type (a data cable, a group, a port in use).

**Docker:** nothing to set up. The compose file finds any USB radio (whatever its brand, whichever port, plugged in before or after
starting, and again after a reset). The container learns the device's group when it starts, so if the radio was plugged in
afterwards and LoRaPedia says "Permission denied", run `docker compose restart lorapedia` once. The rules and what they allow are
explained in the "USB RADIO" comment of [docker-compose.yml](../docker-compose.yml).

### Network (WiFi / Ethernet)

Choose **Network** and enter the radio's IP address or hostname. The radio listens on TCP port 4403 for this.
This works in Docker too.

### Bluetooth

Choose **Bluetooth**, press **Scan** with the radio nearby, and pick it. Bluetooth does not work inside Docker;
use `./run.sh`.

USB (serial), network (TCP) and Bluetooth are the three connections LoRaPedia supports. There is also a
**Simulator** that needs no radio: it lets you type as a fake node from the Dashboard, and nothing goes over the air.

## 4. Check that it works

1. On a **second** Meshtastic device (your phone is fine), open a **direct message** to the LoRaPedia node.
2. Send a question: `what is a quasar?`
3. Watch **Live Feed** in LoRaPedia: the question appears, then the answer, with what became of each message (see section 5).

To check that the radio can transmit at all, without involving a model, send a direct message to a node it has
heard (it refuses broadcasts, unknown nodes, this radio itself and a text longer than the byte limit):

```bash
curl -X POST localhost:8000/api/radio/test-send -H 'content-type: application/json' \
  -d '{"to": "!a1b2c3d4", "text": "hello from LoRaPedia"}'
```

If you have set a web password (Settings → Security), log in on the page first: `curl` is refused without the session cookie.

If nothing arrives, see the troubleshooting table in the [README](../README.md#troubleshooting). The most common
reasons: the question was posted in a channel (LoRaPedia answers **direct messages only** and ignores everything said in a channel), or the two
devices are on different channel keys.

## 5. How replies are sent, and how to tell they arrived

**Direct messages only.** LoRaPedia answers only a direct message addressed to its own radio, and the reply goes to the person who
asked, as a direct message. It never posts to a public channel: that is not a setting, and the radio adapter has no way to broadcast
an answer. (A public post that you type yourself on the Messages page is a separate path, off by default, that the AI cannot reach.)

**Acknowledgements.** Every reply is sent asking the mesh to confirm it. The Live Feed shows one state per answer, the worst of its parts:

| State | Meaning |
|---|---|
| Sent, waiting | Sent; nothing heard back yet. |
| Passed on | A neighbour was heard passing it on, but the addressee has not confirmed it. Often it did arrive. |
| Delivered | The addressee itself confirmed it. An answer counts as delivered only when every part was. |
| Not confirmed | Still "sent" three minutes later: nothing was heard. It may have arrived, because the confirmation can be lost on the way. |
| Failed | The mesh reported that it could not be delivered, with the reason in words (for example no route, or no acknowledgement after the retries). |

**Hop limit.** A reply may pass through at most the hop limit of relays (Radio → Replies; 3 by default, 1 to 7). Higher reaches farther
and uses more airtime for everyone.

**Split answers.** An answer that does not fit in one message goes out in numbered parts, `(1/3)`, up to the part limit. By default the
parts are sent one at a time, with a pause between them (5 seconds by default), and the next part waits until the radio reports the
previous one delivered (a part that was only passed on counts as heard when the wait runs out). Radio → Replies sets:

- **Wait for each part to be acknowledged** (on by default) and how long to wait for each (60 seconds by default, 5 to 300). While LoRaPedia waits,
  other questions wait their turn.
- **Send again if not acknowledged** (up to 2 more times by default, 0 = never): each try is allowed one more relay than the one before
  (by default, the hop limit goes 3, 4, 5, and never above 7), and each waits for its own acknowledgement. If you send the same part
  again only because the acknowledgement was lost, the person may receive it twice. Retries cost airtime.
- If every try is missed, LoRaPedia stops spending airtime on that person: the rest is **held**, and the person sends `?more` to get it.
- With **Send all parts automatically** off, only part 1 is sent, with ` ?more` added, and the person asks for the rest.

An answer in a single message is never waited for or sent again. A radio that gives no message id (and the simulator) cannot be followed.

**A failure when the devices are right next to each other.** Two radios placed side by side hear each other at an extreme signal. A signal
stronger than about -35 dBm (normal links are -60 to -120 dBm) overloads the receiver, so it cannot decode properly and acknowledgements
are lost although the device is right there. When a delivery fails to a node whose last signal was that strong, the failure text in the
Live Feed and the log says so, with the signal, and suggests moving the radios a few metres apart (or to different rooms) for testing.
This hint needs the mesh data to be recorded (Settings → Mesh data), because the signal comes from there.

The common cause is the radio's own **transmit power**. LoRaPedia's replies come from your radio, and at full power (some radios are set to 30 dBm) a few feet
away they overload the other radio's receiver, while that radio's own weaker messages reach you reliably: messages to the node work, replies are lost. When
such failures have happened in the last day and the transmit power is above 10 dBm, the Radio and Radio settings pages show a banner with a button that lowers
it to 10 dBm. It is the ordinary radio settings change: it needs editing turned on (Settings → Mesh and radio), keeps a copy of the old settings, and
restarts the radio for a few seconds. Raise the power again (Radio settings → LoRa → Transmit power) before using the node at a distance, because a
lower power shortens the range.

## Good manners on a shared mesh

LoRa airtime is a shared, slow resource. LoRaPedia is deliberately polite by default: one question per node per
minute (a faster one is held until its turn, and a node that keeps sending before its turn gets a "Slow down" and then a timeout), one
reply at a time, a pause between messages, and short answers. If your mesh is busy, lower the hop
limit, keep multi-part answers to 2 or 3 parts, turn retries down, and consider "send part 1, rest on `?more`".
