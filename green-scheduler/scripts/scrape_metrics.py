#!/usr/bin/env python3
"""Scrape the local custom scheduler's /metrics endpoint with kubeconfig client-cert auth.

Usage: python3 scripts/scrape_metrics.py <kubeconfig> <out_file> [--url URL]

The scheduler serves https://127.0.0.1:10269/metrics (see green-plugin/scripts/start.sh).
kind kubeconfigs authenticate with client certificates: the cert/key are decoded
into a private temp directory (mode 700, files 600), used for one request, and
deleted immediately. Only scheduler latency metric lines are written to
<out_file>; no credentials are written or printed.
"""
import argparse
import base64
import os
import shutil
import ssl
import subprocess
import tempfile
import urllib.request

KEEP = ('scheduler_scheduling_attempt_duration_seconds',
        'scheduler_plugin_execution_duration_seconds',
        'scheduler_framework_extension_point_duration_seconds',
        'scheduler_schedule_attempts_total',
        'scheduler_scheduling_algorithm_duration_seconds',
        'scheduler_plugin_evaluation_total',
        'scheduler_pod_scheduling_sli_duration_seconds')


def jsonpath(kubeconfig, path):
    return subprocess.check_output(['kubectl', '--kubeconfig', kubeconfig, 'config', 'view',
                                    '--raw', '--minify', '-o', f'jsonpath={path}'], text=True)


def scrape(kubeconfig, url):
    tmp = tempfile.mkdtemp(prefix='sched-cert-')
    try:
        os.chmod(tmp, 0o700)
        crt, key = os.path.join(tmp, 'c.crt'), os.path.join(tmp, 'c.key')
        for path, field in [(crt, 'client-certificate-data'), (key, 'client-key-data')]:
            data = base64.b64decode(jsonpath(kubeconfig, '{.users[0].user.' + field + '}'))
            fd = os.open(path, os.O_WRONLY | os.O_CREAT, 0o600)
            with os.fdopen(fd, 'wb') as f:
                f.write(data)
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE  # local scheduler serves a self-signed cert on 127.0.0.1
        ctx.load_cert_chain(crt, key)
        return urllib.request.urlopen(url, context=ctx, timeout=10).read().decode()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('kubeconfig')
    p.add_argument('out_file')
    p.add_argument('--url', default='https://127.0.0.1:10269/metrics')
    args = p.parse_args()
    body = scrape(args.kubeconfig, args.url)
    lines = [l for l in body.splitlines() if l.startswith(KEEP) or
             (l.startswith('#') and any(k in l for k in KEEP))]
    with open(args.out_file, 'w') as f:
        f.write('\n'.join(lines) + '\n')
    print(f'{len(lines)} metric lines -> {args.out_file}')


if __name__ == '__main__':
    main()
