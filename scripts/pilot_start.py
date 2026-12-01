#!/usr/bin/env python3
# SPDX-License-Identifier: Elastic-2.0
"""Start a two-person supplier comparison trial from the unpacked Linux bundle."""
import argparse
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

from compose_upgrade import BackupError, load_candidate

ROOT = Path(__file__).resolve().parents[1]


def start(args):
    if sys.platform != 'linux' or not 1 <= args.port <= 65535 or not re.fullmatch(r'[a-z0-9][a-z0-9-]{0,32}', args.name):
        raise ValueError('Choose a Linux host, a valid port and a short lowercase trial name.')
    project = 'runverge-offers-' + args.name
    with tempfile.TemporaryDirectory(prefix='runverge-docker-') as scratch:
        image, _ = load_candidate(Path(scratch))
        docker = ['docker', '--host', 'unix:///var/run/docker.sock']
        env = {'PATH': os.environ.get('PATH', os.defpath), 'DOCKER_CONFIG': scratch,
               'RUNVERGE_PILOT_IMAGE': image, 'RUNVERGE_PILOT_PORT': str(args.port)}
        compose = [*docker, 'compose', '--env-file', '/dev/null', '-p', project, '-f', str(ROOT/'deploy/pilot.compose.yaml'),
                   '-f', str(ROOT/'deploy/supplier-pilot.compose.yaml')]

        def run(argv, **kwargs):
            return subprocess.run(argv, env=env, check=True, **kwargs)

        installed = run([*compose, 'ps', '-aq', 'api'], capture_output=True, text=True).stdout.strip()
        if installed and run([*docker, 'inspect', '--format', '{{.Image}}', installed], capture_output=True, text=True).stdout.strip() != image:
            raise ValueError('A different release uses this trial name. Choose --name and --port for a separate trial.')
        if args.model_file:
            with args.model_file.open('rb') as weights:
                run([*compose, 'run', '--rm', '--no-deps', '-T', 'model-fetch', 'ollama-qwen-stdin'], stdin=weights)
        run([*compose, 'up', '--detach', '--no-build', '--wait', '--wait-timeout', '3900'])
        access = Path(tempfile.mkdtemp(prefix=project+'-access-'))
        for source, name in [('bootstrap','owner'), ('contributor','buyer'), ('reviewer','reviewer')]:
            destination = access / (name+'.json')
            run([*compose, 'cp', 'seed:/state/'+source+'.json', str(destination)])
            destination.chmod(0o600)
        print(f'Workspace   http://127.0.0.1:{args.port}\nPrivate sign-in files   {access}\n'
              'Open Workspace in separate browser profiles for the buyer and the reviewer.\n'
              'Use organization_id and token from buyer.json or reviewer.json to sign in. For your first task, choose Supplier offer comparison.\n'
              f'From this directory, pause the trial with docker compose -p {project} -f deploy/pilot.compose.yaml -f deploy/supplier-pilot.compose.yaml stop.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=8080)
    parser.add_argument('--name', default='trial', help='separate trial name for this host')
    parser.add_argument('--model-file', type=Path, help='optional previously downloaded pinned Qwen GGUF')
    args = parser.parse_args()
    try:
        start(args)
    except (OSError, ValueError, BackupError, subprocess.CalledProcessError) as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
