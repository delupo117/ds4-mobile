#!/data/data/com.termux/files/usr/bin/bash
su -c 'for p in $(ps -ef | awk "/[d]s4_mobile_daemon.py/ && !/sh -c/ {print \$2}"); do kill -TERM "$p" 2>/dev/null || true; done'
echo "DAEMON_ENCERRADO"
