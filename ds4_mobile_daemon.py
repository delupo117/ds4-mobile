#!/usr/bin/env python3
import fcntl
import glob
import os
import signal
import stat
import struct
import threading
import time

CONF_PATH = "/data/local/tmp/ds4_mobile_macro.conf"
STATS_PATH = "/data/local/tmp/ds4_mobile_stats.txt"
YY_BTN = 0x133          # Triângulo
SHARE_BTN = 0x13A       # Share
EVIOCGRAB = 0x40044590
EVIOCGID = 0x80084502

EVENT_STRUCT = struct.Struct("llHHi")
EVENT_SIZE = EVENT_STRUCT.size

UI_SET_EVBIT = 0x40045564
UI_SET_KEYBIT = 0x40045565
UI_SET_ABSBIT = 0x40045567
UI_DEV_CREATE = 0x5501
UI_DEV_DESTROY = 0x5502
UINPUT_MAX_NAME_SIZE = 80
UINPUT_USER_DEV_STRUCT = struct.Struct(f"{UINPUT_MAX_NAME_SIZE}sHHHHi64i64i64i64i")

lock = threading.Lock()
write_lock = threading.Lock()
fd = None
holding = False
touch_share_active = False
hidden_nodes = {}
stats = {"poll_ms": 0.0, "last_ms": 0.0, "daemon_ms": 0.0, "updated": 0.0}

cfg = {
    "trigger": "TOUCHPAD_RIGHT",
    "target_btn": YY_BTN,
    "delay": 0.035,     # 35ms pausa entre ciclos YY
    "press": 0.030,     # 30ms botão pressionado
    "gap": 0.025,       # 25ms intervalo dentro do par YY
    "repeat_held": True,
    "enabled": True,
    "touch_left_share": True,
    "block_share": False,
}


def sleep_until(deadline):
    rem = deadline - time.monotonic()
    if rem > 0.002:
        time.sleep(rem - 0.0015)
    while time.monotonic() < deadline:
        pass


def hide_dev_node(path):
    try:
        st = os.stat(path)
        hidden_nodes[path] = (st.st_mode, st.st_rdev, st.st_uid, st.st_gid)
        os.unlink(path)
        print(f"HIDE_OK: {path}", flush=True)
    except OSError as e:
        print(f"HIDE_ERR: {path} -> {e}", flush=True)


def restore_dev_node(path):
    info = hidden_nodes.pop(path, None)
    if not info:
        return
    mode, rdev, uid, gid = info
    if not os.path.exists(f"/sys/class/input/{os.path.basename(path)}"):
        return
    try:
        if not os.path.exists(path):
            os.mknod(path, mode, rdev)
            os.chmod(path, stat.S_IMODE(mode))
            os.chown(path, uid, gid)
            print(f"RESTORE_OK: {path}", flush=True)
    except OSError:
        pass


def close_uinput():
    global fd
    with write_lock:
        if fd is not None:
            try:
                fcntl.ioctl(fd, UI_DEV_DESTROY)
            except OSError:
                pass
            try:
                os.close(fd)
            except OSError:
                pass
            fd = None


def handle_exit(signum, frame):
    close_uinput()
    for path in list(hidden_nodes.keys()):
        restore_dev_node(path)
    os._exit(0)


def send_raw(ev_type, code, value):
    with write_lock:
        if fd is None:
            return
        try:
            os.write(fd, EVENT_STRUCT.pack(0, 0, ev_type, code, value))
        except OSError:
            pass


def send_key_sync(code, value):
    with write_lock:
        if fd is None:
            return
        try:
            os.write(
                fd,
                EVENT_STRUCT.pack(0, 0, 0x01, code, value)
                + EVENT_STRUCT.pack(0, 0, 0x00, 0, 0),
            )
        except OSError:
            pass


def init_uinput(pad_f, dev_name):
    global fd
    close_uinput()

    u_fd = os.open("/dev/uinput", os.O_WRONLY | os.O_NONBLOCK)
    fcntl.ioctl(u_fd, UI_SET_EVBIT, 0x00)
    fcntl.ioctl(u_fd, UI_SET_EVBIT, 0x01)
    fcntl.ioctl(u_fd, UI_SET_EVBIT, 0x03)

    common_keys = [
        0x130, 0x131, 0x132, 0x133, 0x134, 0x135,
        0x136, 0x137, 0x138, 0x139, 0x13A, 0x13B,
        0x13C, 0x13D, 0x13E,
    ]
    for k in common_keys:
        fcntl.ioctl(u_fd, UI_SET_KEYBIT, k)

    common_abs = [0x00, 0x01, 0x02, 0x03, 0x04, 0x05, 0x10, 0x11]
    absmax = [0] * 64
    absmin = [0] * 64
    absfuzz = [0] * 64
    absflat = [0] * 64
    for a in common_abs:
        fcntl.ioctl(u_fd, UI_SET_ABSBIT, a)
        if a in (0x10, 0x11):
            absmin[a], absmax[a] = -1, 1
        else:
            absmin[a], absmax[a] = 0, 255

    bustype, vendor, product, version = 0x03, 0x054C, 0x0CE6, 1
    if pad_f is not None:
        try:
            gid_buf = bytearray(8)
            fcntl.ioctl(pad_f.fileno(), EVIOCGID, gid_buf)
            bustype, vendor, product, version = struct.unpack("4H", gid_buf)
        except OSError:
            pass

        EVIOCGABS = lambda axis: (2 << 30) | (24 << 16) | (0x45 << 8) | axis
        for a in common_abs:
            try:
                buf = bytearray(24)
                fcntl.ioctl(pad_f.fileno(), EVIOCGABS(a), buf)
                _, amin, amax, afuzz, aflat, _ = struct.unpack("6i", buf)
                if amax > amin:
                    absmin[a] = amin
                    absmax[a] = amax
                    absfuzz[a] = afuzz
                    absflat[a] = aflat
            except OSError:
                pass

    name_bytes = f"{dev_name} (HyperMacro)".encode("utf-8")[: UINPUT_MAX_NAME_SIZE - 1].ljust(
        UINPUT_MAX_NAME_SIZE, b"\x00"
    )
    dev_struct = UINPUT_USER_DEV_STRUCT.pack(
        name_bytes,
        bustype,
        vendor,
        product,
        version,
        0,
        *absmax,
        *absmin,
        *absfuzz,
        *absflat,
    )
    os.write(u_fd, dev_struct)
    fcntl.ioctl(u_fd, UI_DEV_CREATE)
    with write_lock:
        fd = u_fd
    print(f"CLONE_SINGLE_OK: {dev_name} ({vendor:04x}:{product:04x})", flush=True)


def parse_conf():
    if not os.path.exists(CONF_PATH):
        return
    try:
        lines = open(CONF_PATH, "r", encoding="utf-8").read().splitlines()
    except OSError:
        return

    with lock:
        for raw in lines:
            line = raw.strip()
            if not line or "=" not in line:
                continue
            k, v = [x.strip() for x in line.split("=", 1)]
            if k == "trigger":
                cfg["trigger"] = v.upper()
            elif k == "target_btn":
                try:
                    cfg["target_btn"] = int(v, 0)
                except ValueError:
                    pass
            elif k == "delay_ms":
                try:
                    cfg["delay"] = max(10, min(500, int(v))) / 1000.0
                except ValueError:
                    pass
            elif k == "press_ms":
                try:
                    cfg["press"] = max(10, min(200, int(v))) / 1000.0
                except ValueError:
                    pass
            elif k == "gap_ms":
                try:
                    cfg["gap"] = max(10, min(300, int(v))) / 1000.0
                except ValueError:
                    pass
            elif k == "repeat_held":
                cfg["repeat_held"] = v in ("1", "true", "True", "yes")
            elif k == "enabled":
                cfg["enabled"] = v in ("1", "true", "True", "yes")
            elif k == "map.TOUCHPAD_LEFT":
                cfg["touch_left_share"] = v.lower().startswith("remap:share")
            elif k == "map.SHARE":
                cfg["block_share"] = v.lower().startswith("block:")


def write_stats():
    now = time.monotonic()
    with lock:
        active = (now - stats["updated"]) < 0.5
        p_ms = stats["poll_ms"] if active else 0.0
        l_ms = stats["last_ms"] if active else 0.0
        d_ms = stats["daemon_ms"] if active else 0.0
    hz = (1000.0 / p_ms) if p_ms > 0.1 else 0.0
    try:
        tmp = STATS_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as sf:
            sf.write(f"input_ms={p_ms:.2f}\nlast_ms={l_ms:.2f}\ndaemon_ms={d_ms:.2f}\nhz={hz:.0f}\n")
        os.chmod(tmp, 0o644)
        os.replace(tmp, STATS_PATH)
    except OSError:
        pass


def conf_loop():
    while True:
        parse_conf()
        write_stats()
        time.sleep(0.1)


def find_devs():
    pad, pad_name, touch = None, "Wireless Controller", None
    for p in sorted(glob.glob("/sys/class/input/event*/device/name")):
        d = os.path.dirname(p)
        if "/virtual/input/" in os.path.realpath(d):
            continue
        ev = "/dev/input/" + p.split("/")[4]
        if not os.path.exists(ev):
            continue
        try:
            raw_n = open(p).read().strip()
        except Exception:
            continue
        n = raw_n.lower()
        if "hypermacro" in n:
            continue
        if any(k in n for k in ("wireless controller", "dualshock", "dualsense", "gamepad", "sony")):
            if "touchpad" in n:
                touch = ev
            elif all(x not in n for x in ("motion", "imu", "audio", "headset")):
                pad, pad_name = ev, raw_n
    return pad, pad_name, touch


def matches_trigger(code, trig):
    mapping = {
        "SQUARE": (0x134, 0x130),
        "X": (0x130, 0x131),
        "O": (0x131, 0x132),
        "L1": (0x136,),
        "R1": (0x137,),
        "L3": (0x13D,),
        "R3": (0x13E,),
    }
    return code in mapping.get(trig, ())


def yy_worker():
    global holding
    while True:
        with lock:
            on = holding and cfg["enabled"]

        if not on:
            time.sleep(0.004)
            continue

        t = time.monotonic()
        while True:
            with lock:
                p_dur = cfg["press"]
                g_dur = cfg["gap"]
                d_dur = cfg["delay"]
                btn = cfg["target_btn"]

            # 1º toque do par (Y)
            send_key_sync(btn, 1)
            t += p_dur
            sleep_until(t)
            send_key_sync(btn, 0)

            # Intervalo entre o 1º e 2º toque (25ms)
            t += g_dur
            sleep_until(t)

            # 2º toque do par (Y) - fecha sempre em número par
            send_key_sync(btn, 1)
            t += p_dur
            sleep_until(t)
            send_key_sync(btn, 0)

            # Pausa do ciclo (35ms) antes de repetir enquanto segurado
            t += d_dur
            sleep_until(t)

            now = time.monotonic()
            if now > t + 0.05:
                t = now

            with lock:
                if not (holding and cfg["enabled"] and cfg["repeat_held"]):
                    holding = False
                    break


def touch_loop():
    global holding, touch_share_active
    lx = 1200
    btn_touch = False
    btn_click = False
    touch_down = False

    while True:
        _, _, touch_ev = find_devs()
        if not touch_ev:
            time.sleep(0.4)
            continue
        tf = None
        try:
            tf = open(touch_ev, "rb", buffering=0)
            try:
                fcntl.ioctl(tf.fileno(), EVIOCGRAB, 1)
                print(f"TOUCH_GRAB_OK: {touch_ev}", flush=True)
            except OSError as e:
                print(f"TOUCH_GRAB_ERR: {e}", flush=True)
            hide_dev_node(touch_ev)

            while True:
                data = tf.read(EVENT_SIZE)
                if not data or len(data) < EVENT_SIZE:
                    break
                _, _, t, c, v = EVENT_STRUCT.unpack(data)
                if t == 0x03 and c in (0x35, 0x00):
                    lx = v
                elif t == 0x01 and c == 0x14A:
                    btn_touch = (v != 0)
                elif t == 0x01 and c == 0x110:
                    btn_click = (v != 0)
                elif t == 0x00 and c == 0x00:
                    active = btn_touch or btn_click
                    if active and not touch_down:
                        touch_down = True
                        side = "TOUCHPAD_LEFT" if lx < 960 else "TOUCHPAD_RIGHT"
                        with lock:
                            trig = cfg["trigger"]
                            l_share = cfg["touch_left_share"]
                        if side == "TOUCHPAD_LEFT" and l_share and not touch_share_active:
                            touch_share_active = True
                            send_key_sync(SHARE_BTN, 1)
                        if trig in (side, "TOUCHPAD_BOTH"):
                            with lock:
                                holding = True
                    elif not active and touch_down:
                        touch_down = False
                        if touch_share_active:
                            touch_share_active = False
                            send_key_sync(SHARE_BTN, 0)
                        with lock:
                            if holding and cfg["trigger"].startswith("TOUCHPAD"):
                                holding = False
        except OSError:
            pass
        finally:
            btn_touch = False
            btn_click = False
            touch_down = False
            if touch_share_active:
                touch_share_active = False
                send_key_sync(SHARE_BTN, 0)
            if tf is not None:
                try:
                    fcntl.ioctl(tf.fileno(), EVIOCGRAB, 0)
                except OSError:
                    pass
                try:
                    tf.close()
                except OSError:
                    pass
            restore_dev_node(touch_ev)
            time.sleep(0.4)


def pad_loop():
    global holding
    while True:
        pad_ev, pad_name, _ = find_devs()
        if not pad_ev:
            time.sleep(0.3)
            continue
        pf = None
        try:
            pf = open(pad_ev, "rb", buffering=0)
            try:
                fcntl.ioctl(pf.fileno(), EVIOCGRAB, 1)
                print(f"PAD_GRAB_OK: {pad_ev}", flush=True)
            except OSError as e:
                print(f"PAD_GRAB_ERR: {e}", flush=True)
            init_uinput(pf, pad_name)
            hide_dev_node(pad_ev)

            last_syn = None
            ema_ms = 0.0
            while True:
                data = pf.read(EVENT_SIZE * 32)
                if not data:
                    break
                t_read = time.monotonic()
                for i in range(0, len(data) - EVENT_SIZE + 1, EVENT_SIZE):
                    sec, usec, t, c, v = EVENT_STRUCT.unpack_from(data, i)
                    if t == 0x01 and c in (0x110, 0x14A):
                        continue
                    with lock:
                        trig = cfg["trigger"]
                        blk_share = cfg["block_share"]
                    if t == 0x01 and c == SHARE_BTN and blk_share:
                        continue
                    if t == 0x01 and not trig.startswith("TOUCHPAD") and matches_trigger(c, trig):
                        with lock:
                            holding = (v != 0)
                    send_raw(t, c, v)
                    if t == 0x00 and c == 0x00:
                        ev_ts = sec + usec / 1e6
                        if last_syn is not None:
                            dt_ms = (ev_ts - last_syn) * 1000.0
                            if 0.2 <= dt_ms <= 50.0:
                                ema_ms = dt_ms if ema_ms == 0.0 else (ema_ms * 0.8 + dt_ms * 0.2)
                                d_ms = (time.monotonic() - t_read) * 1000.0
                                with lock:
                                    stats["poll_ms"] = ema_ms
                                    stats["last_ms"] = dt_ms
                                    stats["daemon_ms"] = d_ms
                                    stats["updated"] = time.monotonic()
                        last_syn = ev_ts
        except OSError:
            pass
        finally:
            if pf is not None:
                try:
                    fcntl.ioctl(pf.fileno(), EVIOCGRAB, 0)
                except OSError:
                    pass
                try:
                    pf.close()
                except OSError:
                    pass
            send_key_sync(YY_BTN, 0)
            close_uinput()
            restore_dev_node(pad_ev)
            with lock:
                holding = False
            time.sleep(0.4)


def main():
    signal.signal(signal.SIGTERM, handle_exit)
    signal.signal(signal.SIGINT, handle_exit)
    parse_conf()
    threading.Thread(target=conf_loop, daemon=True).start()
    threading.Thread(target=yy_worker, daemon=True).start()
    threading.Thread(target=touch_loop, daemon=True).start()
    pad_loop()


if __name__ == "__main__":
    main()
