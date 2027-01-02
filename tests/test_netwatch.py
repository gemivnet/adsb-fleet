"""A node without network reboots itself, but not over and over."""
import os
import pathlib
import subprocess

SCRIPT = pathlib.Path(__file__).resolve().parent.parent / "node/scripts/node-netwatch.sh"


class Node:
    def __init__(self, tmp):
        self.tmp, self.state = tmp, tmp / "state"
        (tmp / "bin").mkdir()
        (tmp / "routes").write_text("Iface\tDestination\tGateway\nwlan0\t00000000\t0100000A\n")
        self.fake("ip", "sleep 99")     # what it does when the Wi-Fi chip hangs
        self.fake("sleep", "exec /bin/sleep 0.03")
        self.fake("systemctl", 'echo "$*" >>"%s/did"' % tmp)
        self.fake("logger", ":")
        self.fake("sync", ":")
        self.network(gateway=True, internet=True)

    def fake(self, name, body):
        p = self.tmp / "bin" / name
        p.write_text("#!/bin/bash\n%s\n" % body)
        p.chmod(0o755)

    def network(self, gateway, internet):
        self.fake("ping", 'case "${*: -1}" in 1.1.1.1) exit %d ;; 10.0.0.1) exit %d ;; esac; exit 1' % (not internet, not gateway))
        self.fake("curl", "exit %d" % (not internet))

    def minutes(self, n):
        """How many reboots were asked for in n runs."""
        env = {"PATH": "%s/bin:%s" % (self.tmp, os.environ["PATH"]),
               "NETWATCH_ROUTES": str(self.tmp / "routes"), "NETWATCH_RUN": str(self.tmp / "run"), "NETWATCH_STATE": str(self.state)}
        for _ in range(n):
            subprocess.run(["bash", str(SCRIPT)], env=env)
        did = self.tmp / "did"
        lines = did.read_text().splitlines() if did.exists() else []
        did.unlink(missing_ok=True)
        assert set(lines) <= {"reboot --force"}
        return len(lines)

    def boot(self):
        (self.tmp / "run").unlink(missing_ok=True)


def test_reboots_after_half_an_hour_then_waits_six_hours(tmp_path):
    node = Node(tmp_path)
    assert node.minutes(3) == 0
    node.network(gateway=False, internet=False)
    assert node.minutes(29) == 0
    assert node.minutes(1) == 1
    node.boot()
    assert node.minutes(359) == 0
    assert node.minutes(1) == 1


def test_a_short_outage_starts_the_count_again(tmp_path):
    node = Node(tmp_path)
    node.network(gateway=False, internet=False)
    node.minutes(29)
    node.network(gateway=True, internet=True)
    node.minutes(1)
    node.network(gateway=False, internet=False)
    assert node.minutes(29) == 0


def test_either_the_router_or_the_internet_is_enough(tmp_path):
    node = Node(tmp_path)
    node.network(gateway=False, internet=True)
    assert node.minutes(35) == 0
    node.network(gateway=True, internet=False)
    assert node.minutes(35) == 0


def test_a_check_that_hangs_counts_as_no_network(tmp_path):
    node = Node(tmp_path)
    node.fake("ping", "exec /bin/sleep 3")
    (tmp_path / "run").write_text("28\n")
    assert node.minutes(1) == 0
    assert node.minutes(1) == 1


def test_a_card_that_cannot_be_written_does_not_reboot_every_half_hour(tmp_path):
    node = Node(tmp_path)
    node.network(gateway=False, internet=False)
    (tmp_path / "file").write_text("")
    node.state = tmp_path / "file" / "state"    # cannot be created
    (tmp_path / "run").write_text("28\n")
    assert node.minutes(5) == 0
    (tmp_path / "run").write_text("359\n")
    assert node.minutes(1) == 1
