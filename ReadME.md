need to run this commands for conect docker's container with VNC in side container
```
    1  USER=root vncserver :1
    2  USER=root vncserver -kill :1
    3  printf '%s\n' '#!/bin/sh' 'unset SESSION_MANAGER' 'unset DBUS_SESSION_BUS_ADDRESS' 'startxfce4 &' > ~/.vnc/xstartup
    4  chmod +x ~/.vnc/xstartup
    5  USER=root vncserver :1
```
