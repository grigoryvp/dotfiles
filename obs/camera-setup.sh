#!/bin/sh
# Fixed focus, white balance and exposure for the front camera. Run by the
# "camera" shell function and by OBS on virtual camera start; OBS has no
# ~/.local/bin in PATH.

uvc() {
  "$HOME/.local/bin/uvc-util" -V 0x046d:0x0893 "$@"
}

printf '\nFRONT\n'
uvc -g brightness
uvc -g sharpness
uvc -g contrast
uvc -g saturation
uvc -s auto-focus=false
uvc -s focus-abs=0
uvc -s auto-white-balance-temp=false
uvc -s white-balance-temp=6000
uvc -s auto-exposure-mode=1
uvc -s exposure-time-abs=400
uvc -s gain=20
uvc -g backlight-compensation
uvc -g zoom-abs
uvc -g power-line-frequency
uvc -g auto-exposure-priority
uvc -g roll-abs
