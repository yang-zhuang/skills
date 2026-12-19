"""把本地 .sh 上传到远端并执行，边跑边回显。

用法：
  WB_PW='...' py12/python.exe scripts/run-remote-script.py scripts/xxx.sh
  WB_PW='...' py12/python.exe scripts/run-remote-script.py scripts/xxx.sh --timeout 900
"""

import os
import posixpath
import sys
import time

import paramiko

sys.stdout.reconfigure(encoding="utf-8")

HOST = "connect.westd.seetacloud.com"
PORT = 29008
USER = "root"
PW = os.environ["WB_PW"]
REMOTE_DIR = "/root/wb-scripts"


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 1
    local = sys.argv[1]
    timeout = 600
    if "--timeout" in sys.argv:
        timeout = int(sys.argv[sys.argv.index("--timeout") + 1])
    name = os.path.basename(local)
    remote = posixpath.join(REMOTE_DIR, name)

    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(
        HOST, port=PORT, username=USER, password=PW,
        look_for_keys=False, allow_agent=False,
        timeout=20, banner_timeout=30, auth_timeout=30,
    )
    client.exec_command("mkdir -p " + REMOTE_DIR, timeout=20)[1].channel.recv_exit_status()

    sftp = client.open_sftp()
    sftp.put(local, remote)
    sftp.close()
    print("[上传] %s -> %s" % (local, remote))

    chan = client.get_transport().open_session()
    chan.exec_command("bash " + remote)
    start = time.time()
    while True:
        if chan.recv_ready():
            sys.stdout.write(chan.recv(65536).decode("utf-8", "replace"))
            sys.stdout.flush()
        if chan.recv_stderr_ready():
            sys.stdout.write(chan.recv_stderr(65536).decode("utf-8", "replace"))
            sys.stdout.flush()
        if chan.exit_status_ready():
            while chan.recv_ready():
                sys.stdout.write(chan.recv(65536).decode("utf-8", "replace"))
            break
        if time.time() - start > timeout:
            print("\n[超时 %d 秒，放弃等待]" % timeout)
            break
        time.sleep(0.3)

    print("\n[退出码] %s  用时 %.1f 秒" % (chan.recv_exit_status(), time.time() - start))
    client.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
