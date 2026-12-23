#!/usr/bin/env python3
"""本地 TCP 转发器：127.0.0.1:19520 -> 36.139.225.58:9520

在 gg 代理下运行本脚本，出站流量走代理出口（规避平台 WAF 对服务器 IP 的封禁）。
用法: gg -s "<订阅链接>" python3 deploy/platform_relay.py
（用阻塞 socket + 线程，因为 gg 对 asyncio 非阻塞连接支持不好）
"""
import socket
import threading

LISTEN_HOST = '127.0.0.1'
LISTEN_PORT = 19520
TARGET_HOST = '36.139.225.58'
TARGET_PORT = 9520


def pipe(src, dst):
    try:
        while True:
            data = src.recv(65536)
            if not data:
                break
            dst.sendall(data)
    except Exception:
        pass
    finally:
        try:
            dst.shutdown(socket.SHUT_WR)
        except Exception:
            pass


def handle(client):
    try:
        print('[relay] conn accepted', flush=True)
        remote = socket.create_connection((TARGET_HOST, TARGET_PORT), timeout=20)
        remote.settimeout(None)
        t = threading.Thread(target=pipe, args=(client, remote), daemon=True)
        t.start()
        pipe(remote, client)
        t.join(timeout=30)
    except Exception as e:
        print(f'[relay] error: {e}', flush=True)
    finally:
        try:
            client.close()
        except Exception:
            pass


def main():
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind((LISTEN_HOST, LISTEN_PORT))
    srv.listen(128)
    print(f'[relay] listening {LISTEN_HOST}:{LISTEN_PORT} -> {TARGET_HOST}:{TARGET_PORT}', flush=True)
    while True:
        client, _ = srv.accept()
        threading.Thread(target=handle, args=(client,), daemon=True).start()


if __name__ == '__main__':
    main()
