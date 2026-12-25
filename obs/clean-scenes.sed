# Git clean filter for "scenes/main.json", used as "sed -E -f".

# With "Scale to Window" OBS derives it from the window size, which differs
# per machine, and ignores it on load.
s/("scaling_level": )-?[0-9]+/\10/

# "capture-on-demand.lua" moves the display between two keys as the virtual
# camera starts and stops, and OBS reorders them. Commit it always parked.
/"capture_on_demand_display_uuid"/{
  N
  s/^( *)("capture_on_demand_display_uuid": ")([^"]*)",\n *"display_uuid": "([^"]*)"/\1"display_uuid": "",\n\1\2\3\4"/
}
# Not parked even once yet
s/^( *)"display_uuid": "([^"]+)"/\1"display_uuid": "",\n\1"capture_on_demand_display_uuid": "\2"/
