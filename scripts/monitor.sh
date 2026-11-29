#!/data/data/com.termux/files/usr/bin/bash
while true; do
  clear
  su -c 'cat /data/local/tmp/ds4_mobile_stats.txt 2>/dev/null || echo "AGUARDANDO..."'
  sleep 0.15
done
