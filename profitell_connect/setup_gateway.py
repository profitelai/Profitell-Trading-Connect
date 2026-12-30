"""Unpacks and starts IBKR's own Client Portal Gateway.

You download the gateway from IBKR yourself; it is not included here.
"""
import glob
import os
import re
import signal
import socket
import subprocess
import zipfile

PORT = 5001  # IBKR's default, 5000, is taken by AirPlay on recent Macs
HOME = os.environ.get("PROFITELL_HOME") or os.path.join(os.path.expanduser("~"), ".profitell-connect")
GATEWAY_DIR = os.path.join(HOME, "gateway")
DOWNLOADS = os.environ.get("PROFITELL_DOWNLOADS") or os.path.join(os.path.expanduser("~"), "Downloads")
IN_DOCKER = os.environ.get("PROFITELL_DOCKER") == "1"


def find_zip(folder=DOWNLOADS):
    matches = glob.glob(os.path.join(folder, "clientportal*.zip"))
    return max(matches, key=os.path.getmtime) if matches else None


def unpack(zip_path, dest=GATEWAY_DIR, allow_docker=None):
    root = os.path.realpath(dest)
    with zipfile.ZipFile(zip_path) as archive:
        for name in archive.namelist():
            target = os.path.realpath(os.path.join(root, name))
            if target != root and not target.startswith(root + os.sep):
                raise ValueError("the zip file tries to write outside its folder; do not use it")
        archive.extractall(root)
    lock_down(os.path.join(root, "root", "conf.yaml"), allow_docker=IN_DOCKER if allow_docker is None else allow_docker)


def lock_down(conf, allow_docker=False):
    """Sets our port and lets only this computer use the gateway. IBKR's own default
    also lets in other computers on your network. Inside Docker (where compose binds
    127.0.0.1:5001 on the host), private container-bridge ranges are permitted so
    the host browser can reach https://localhost:5001. If the file does not look as
    expected it is removed, so the gateway cannot be started half set up."""
    with open(conf) as f:
        text = f.read()
    text, ports = re.subn(r"(?m)^([ \t]*listenPort:[ \t]*)\d+", r"\g<1>%d" % PORT, text)
    if allow_docker:
        allow_repl = r"\g<1>\g<2> 127.0.0.1\n\g<2> 172.*\n\g<2> 192.168.*\n\g<2> 10.*\n"
    else:
        allow_repl = r"\g<1>\g<2> 127.0.0.1\n"
    text, allows = re.subn(r"(?m)^([ \t]*allow:[ \t]*\r?\n)([ \t]*-)[^\n]*\n(?:[ \t]*-[^\n]*\n)*",
                           allow_repl, text)
    if ports != 1 or allows != 1:
        os.remove(conf)
        raise ValueError("IBKR's settings file looks different from what this version expects. "
                         "The gateway was not started.")
    with open(conf, "w") as f:
        f.write(text)


def is_running(port=None):
    with socket.socket() as probe:
        probe.settimeout(1)
        return probe.connect_ex(("127.0.0.1", port or PORT)) == 0


def java_works(java="java"):
    """A Mac without Java still has a `java` command, so run it to be sure."""
    try:
        return subprocess.run([java, "-version"], capture_output=True, timeout=30).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def spawn(command, cwd, log):
    group = {} if os.name == "nt" else {"start_new_session": True}
    return subprocess.Popen(command, cwd=cwd, stdout=log, stderr=subprocess.STDOUT, **group)


def stop(process):
    """Ends the start script and the gateway it launched."""
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], capture_output=True)
        else:
            os.killpg(process.pid, signal.SIGTERM)
        process.wait(timeout=10)
    except (OSError, subprocess.SubprocessError):
        process.kill()


def start(dest=GATEWAY_DIR):
    """Returns the gateway process, or None when one is already running."""
    if is_running():
        return None
    if not os.path.exists(os.path.join(dest, "root", "conf.yaml")):
        zip_path = find_zip()
        if not zip_path:
            raise FileNotFoundError(
                "Download IBKR's Client Portal Gateway (clientportal.gw.zip) into your Downloads "
                "folder, then start this again.")
        print("Unpacking", os.path.basename(zip_path))
        unpack(zip_path, dest)
    if not java_works():
        raise FileNotFoundError("Java is needed for IBKR's gateway. Install it, then start this again.")
    if os.name == "nt":
        command = ["cmd", "/c", "bin\\run.bat", "root\\conf.yaml"]
    else:
        command = ["bash", "bin/run.sh", "root/conf.yaml"]
    os.makedirs(HOME, mode=0o700, exist_ok=True)
    with open(os.path.join(HOME, "gateway.log"), "ab") as log:
        return spawn(command, dest, log)
