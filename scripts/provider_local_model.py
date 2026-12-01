# SPDX-License-Identifier: Elastic-2.0
"""Shared, pinned model weights for dedicated provider deployments."""

import hashlib
import os
from pathlib import Path
import stat
import tempfile

MODEL_SHA256 = '183715c435899236895da3869489cc30ac241476b4971a20285b1a462818a5b4'
MODEL_SIZE = 986048512
MODEL_IMAGE = 'ghcr.io/ggml-org/llama.cpp:server@sha256:4d2de15a0ffbce704777c64026b40512a71e0bbc0b303a5fe5ea9bf71760dff9'

MODEL_ARGS = ['--model', '/models/qwen.gguf', '--alias', 'qwen2.5-1.5b-instruct', '--host', '127.0.0.1',
              '--port', '11434', '--ctx-size', '4096', '--parallel', '1', '--threads', '2']


def cache_path(root):
    return root / '.models' / (MODEL_SHA256 + '.gguf')


def verify(path, *, copy=None, cached=False):
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(descriptor, 'rb') as handle:
        info = os.fstat(handle.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size != MODEL_SIZE:
            raise ValueError('Select the pinned Qwen GGUF model file')
        if cached and (info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) != 0o444 or info.st_nlink != 1):
            raise ValueError('Check the private registry model cache')
        digest = hashlib.sha256()
        remaining = MODEL_SIZE
        while remaining:
            data = handle.read(min(remaining, 1 << 20))
            if not data:
                break
            remaining -= len(data)
            digest.update(data)
            if copy is not None:
                copy.write(data)
        if remaining or handle.read(1) or digest.hexdigest() != MODEL_SHA256:
            raise ValueError('The selected model bytes do not match the pinned Qwen file')


def cache(root, source):
    from provider_provision import private_directory, sync_directory
    path = cache_path(root)
    path.parent.mkdir(mode=0o700, exist_ok=True)
    private_directory(path.parent)
    if os.path.lexists(path):
        verify(path, cached=True)
        return
    if source is None:
        raise ValueError('Provide the pinned GGUF on the first installation')
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        temporary = Path(handle.name)
        try:
            verify(source, copy=handle)
            handle.flush()
            os.fchmod(handle.fileno(), 0o444)
            os.fsync(handle.fileno())
            temporary.replace(path)
            sync_directory(path.parent)
        finally:
            temporary.unlink(missing_ok=True)
