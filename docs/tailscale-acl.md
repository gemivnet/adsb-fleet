# Tailscale ACL for the ADS-B fleet

The ACL policy itself is managed in the Tailscale admin console, not in this
repo. This file records what the policy is expected to contain so a console
change can be reviewed against intent.

## Tags

| Tag | Devices | Advertised by |
|---|---|---|
| `tag:adsb-hub` | the hub VM (`adsb-hub`) | `hub/install.sh` |
| `tag:adsb-node` | every feeder Pi (`adsb-<site>`) | `node/install.sh` |

Both installers use pre-auth, tagged, non-ephemeral keys. Tagged devices do
not key-expire, so a node that has joined once and then sits unplugged for
months still comes back up. The auth key itself does expire.

## Expected policy

```jsonc
{
  "tagOwners": {
    "tag:adsb-hub":  ["autogroup:admin"],
    "tag:adsb-node": ["autogroup:admin"],
  },
  "acls": [
    // Hub pulls each node's streams: 1090 BEAST, 978 raw, tar1090 web.
    {"action": "accept", "src": ["tag:adsb-hub"],
     "dst": ["tag:adsb-node:30005", "tag:adsb-node:30978", "tag:adsb-node:8504"]},
    // My own devices can reach nodes for administration.
    {"action": "accept", "src": ["autogroup:member"], "dst": ["tag:adsb-node:*"]},
  ],
  "ssh": [
    // Tailscale SSH into nodes and hub from my devices.
    {"action": "accept", "src": ["autogroup:member"],
     "dst": ["tag:adsb-node", "tag:adsb-hub"], "users": ["autogroup:nonroot", "root"]},
  ],
}
```

Nodes initiate nothing: there is deliberately no rule with `tag:adsb-node` as
`src`, so a compromised node cannot reach the hub, other nodes, or anything
else on the tailnet. The default deny covers it — keep it that way when
editing the policy.

## Notes

- Node listeners bind broadly but each Pi also runs an nftables rule set
  allowing 30005/30978/8504 only from `tailscale0` and localhost (belt and
  braces with this ACL).
- Do not advertise routes or exit nodes from fleet devices; neither installer
  does.
