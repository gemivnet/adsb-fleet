"""First boot takes the Tailscale key off the card, and only once the install worked."""
import base64
import io
import os
import pathlib
import shutil
import subprocess
import tarfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
SITE_ENV = b"SITE_ID=x\nTS_AUTHKEY=tskey-auth-SECRET\nWIFI_SSID='Host Net'\nWIFI_PSK=hunter2hunter2\n"
NETWORK = "network:\n  version: 2\n"


def b64(data):
    return base64.b64encode(data).decode()


def user_data():
    """The shape node/make-card.sh writes."""
    return ("#cloud-config\nhostname: adsb-x\nwrite_files:\n"
            "  - path: /opt/adsb-node.tar.gz\n    encoding: b64\n    permissions: \"0644\"\n    content: %s\n"
            "  - path: /etc/adsb-node/site.env\n    encoding: b64\n    permissions: \"0600\"\n    content: %s\n"
            "  - path: /usr/local/sbin/adsb-firstboot\n    encoding: b64\n    permissions: \"0755\"\n    content: %s\n"
            "runcmd:\n  - [systemctl, daemon-reload]\n" % (b64(b"tar"), b64(SITE_ENV), b64(b"script")))


def card(tmp_path, install):
    for d in ("opt", "etc/adsb-node", "boot/firmware"):
        (tmp_path / d).mkdir(parents=True)
    with tarfile.open(tmp_path / "opt/adsb-node.tar.gz", "w:gz") as tar:
        info = tarfile.TarInfo("node/install.sh")
        info.size = len(install)
        tar.addfile(info, io.BytesIO(install))
        tar.add(ROOT / "node/scripts/strip-ts-key.py", "node/scripts/strip-ts-key.py")
    (tmp_path / "etc/adsb-node/site.env").write_bytes(SITE_ENV)
    (tmp_path / "boot/firmware/user-data").write_text(user_data())
    (tmp_path / "boot/firmware/network-config").write_text(NETWORK)
    return tmp_path


def boot(root):
    return subprocess.run(["bash", str(ROOT / "node/firstboot/adsb-firstboot")], capture_output=True, text=True,
                          env={"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "ADSB_ROOT": str(root)})


def card_env(root):
    text = (root / "boot/firmware/user-data").read_text()
    block = text.split("path: /etc/adsb-node/site.env")[1]
    return base64.b64decode(block.split("content: ")[1].split("\n")[0])


def test_key_is_removed_after_a_good_install_and_nothing_else(tmp_path):
    root = card(tmp_path, b"exit 0\n")
    out = boot(root)
    assert out.returncode == 0, out.stderr
    assert card_env(root) == SITE_ENV.replace(b"TS_AUTHKEY=tskey-auth-SECRET\n", b"")
    before, after = user_data().splitlines(), (root / "boot/firmware/user-data").read_text().splitlines()
    assert len(before) == len(after) and sum(a != b for a, b in zip(before, after)) == 1
    assert (root / "boot/firmware/network-config").read_text() == NETWORK
    assert b"TS_AUTHKEY" not in (root / "etc/adsb-node/site.env").read_bytes()
    assert (root / "var/lib/adsb-node/installed").exists()


def test_interrupted_install_keeps_the_key_for_the_next_try(tmp_path):
    root = card(tmp_path, b"exit 1\n")
    assert boot(root).returncode != 0
    assert card_env(root) == SITE_ENV
    assert (root / "etc/adsb-node/site.env").read_bytes() == SITE_ENV
    assert not (root / "var/lib/adsb-node/installed").exists()


def test_unexpected_user_data_is_left_alone_and_does_not_fail_the_boot(tmp_path):
    root = card(tmp_path, b"exit 0\n")
    (root / "boot/firmware/user-data").write_text("#cloud-config\n")
    out = boot(root)
    assert out.returncode == 0 and "WARNING" in out.stderr
    assert (root / "boot/firmware/user-data").read_text() == "#cloud-config\n"
    assert (root / "var/lib/adsb-node/installed").exists()


def test_stripping_twice_changes_nothing(tmp_path):
    p = tmp_path / "user-data"
    p.write_text(user_data())
    script = str(ROOT / "node/scripts/strip-ts-key.py")
    subprocess.run([shutil.which("python3"), "-I", script, str(p)], check=True)
    once = p.read_text()
    subprocess.run([shutil.which("python3"), "-I", script, str(p)], check=True)
    assert p.read_text() == once and list(tmp_path.iterdir()) == [p]
