#!/data/data/com.termux/files/usr/bin/bash
su -c '
cp /data/data/com.termux/files/home/ds4-mobile/config/ds4_mobile_macro.conf /data/local/tmp/ds4_mobile_macro.conf
nohup env LD_LIBRARY_PATH=/data/data/com.termux/files/usr/lib /data/data/com.termux/files/usr/bin/python3 /data/data/com.termux/files/home/ds4-mobile/ds4_mobile_daemon.py >/data/local/tmp/ds4_mobile_daemon.log 2>&1 </dev/null &
sleep 2
cat /data/local/tmp/ds4_mobile_daemon.log
'
