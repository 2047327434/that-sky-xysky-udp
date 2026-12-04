#!/usr/bin/env python3
"""Patch the Android 0.35.6 arm64 split to use a self-hosted HTTP/HTTPS host.

This is intentionally version-locked. The string slots and ARM64 ADRP/ADD
references below belong to split_config.arm64_v8a.apk from Sky 0.35.6
(433304). Re-derive them before using another client build.
"""
import argparse
import hashlib
import json
import struct
import zipfile
import zlib
from pathlib import Path

EXPECTED_SOURCE_SHA256 = '51a779dc40918b9fae2c30cace96ea03ee6525324b234a22449445ea1365fb04'
SKYNET = b'http://skynet.radiance.thatgamecompany.com/'
SUPPORT = b'http://%s.support.radiance.thatgamecompany.com/admin/players/player/%s/change/'
OTP_CREATE = b'https://%s.radiance.thatgamecompany.com/starwatch/auth/api/v1/otp/create'
OTP_REVOKE = b'https://%s.radiance.thatgamecompany.com/starwatch/auth/api/v1/otp/revoke'


def main():
    parser = argparse.ArgumentParser(description='Patch libBootloader.so for a self-hosted server')
    parser.add_argument('--source', required=True, help='original split_config.arm64_v8a.apk')
    parser.add_argument('--output', required=True, help='patched split APK')
    parser.add_argument('--host', required=True, help='public HTTP(S) origin, e.g. https://sky.example.com')
    args = parser.parse_args()

    source = Path(args.source)
    output = Path(args.output)
    host = args.host.rstrip('/').encode()
    if not host.startswith((b'http://', b'https://')):
        parser.error('--host must start with http:// or https://')
    source_bytes = source.read_bytes()
    source_hash = hashlib.sha256(source_bytes).hexdigest()
    if source_hash != EXPECTED_SOURCE_SHA256:
        raise SystemExit(
            'source split hash does not match the supported 0.35.6 arm64 build; '
            're-derive the string and ADRP/ADD offsets before patching another build'
        )

    with zipfile.ZipFile(source) as archive:
        entry = archive.getinfo('lib/arm64-v8a/libBootloader.so')
        original = archive.read(entry.filename)
    if entry.compress_type != zipfile.ZIP_STORED:
        raise SystemExit('libBootloader.so must be stored uncompressed')
    library = bytearray(original)
    header = struct.unpack_from('<16sHHIQQQIHHHHHH', library)
    segments = []
    for index in range(header[10]):
        segment = struct.unpack_from('<IIQQQQQQ', library, header[5] + index * header[9])
        if segment[0] == 1:
            segments.append(segment)

    def address_of(offset):
        for _, _, start, address, _, size, _, _ in segments:
            if start <= offset < start + size:
                return address + offset - start
        raise ValueError(offset)

    def offset_of(address):
        for _, _, start, base, _, size, _, _ in segments:
            if base <= address < base + size:
                return start + address - base
        raise ValueError(address)

    changes = []

    def replace_string(old, new):
        if old.count(b'\0') != 0 or original.count(old + b'\0') != 1:
            raise SystemExit(f'unexpected string layout: {old!r}')
        if len(new) > len(old):
            raise SystemExit(f'host too long for {old!r}: {len(new)} > {len(old)}')
        offset = original.index(old + b'\0')
        library[offset:offset + len(old) + 1] = new + bytes(len(old) + 1 - len(new))
        changes.append({'type': 'string', 'offset': offset, 'old': old.decode(), 'new': new.decode()})
        return offset

    skynet = replace_string(SKYNET, host + b'/account/ws')
    support = replace_string(SUPPORT, host + b'/admin/players/player/%s/change/')
    main = host + b'\0'
    main_offset = support + len(host + b'/admin/players/player/%s/change/') + 1
    if main_offset + len(main) > support + len(SUPPORT) + 1:
        raise SystemExit('host does not fit the reserved main-host slot')
    if library[main_offset:main_offset + len(main)] != bytes(len(main)):
        raise SystemExit('main-host slot is not empty')
    library[main_offset:main_offset + len(main)] = main
    for action in (b'create', b'revoke'):
        old = OTP_CREATE if action == b'create' else OTP_REVOKE
        replace_string(old, host + b'/starwatch/auth/api/v1/otp/' + action)

    def redirect_pair(pc, expected, target):
        offset = offset_of(pc)
        adrp, add = struct.unpack_from('<II', original, offset)
        if adrp & 0x9f000000 != 0x90000000 or add & 0xffc00000 != 0x91000000:
            raise SystemExit(f'not an ADRP/ADD pair at {pc:#x}')
        if adrp & 31 != (add >> 5) & 31:
            raise SystemExit(f'register mismatch at {pc:#x}')
        immediate = ((adrp >> 29) & 3) | (((adrp >> 5) & 0x7ffff) << 2)
        if immediate & (1 << 20):
            immediate -= 1 << 21
        old_target = (pc & ~0xfff) + (immediate << 12) + ((add >> 10) & 0xfff)
        if old_target != address_of(original.index(expected + b'\0')):
            raise SystemExit(f'unexpected reference target at {pc:#x}')
        delta = ((target & ~0xfff) - (pc & ~0xfff)) >> 12
        if not -(1 << 20) <= delta < (1 << 20):
            raise SystemExit(f'reference out of range at {pc:#x}')
        encoded = delta & ((1 << 21) - 1)
        new_adrp = (adrp & ~((3 << 29) | (0x7ffff << 5))) | ((encoded & 3) << 29) | ((encoded >> 2) << 5)
        new_add = (add & ~(0xfff << 10)) | ((target & 0xfff) << 10)
        struct.pack_into('<II', library, offset, new_adrp, new_add)
        decoded = ((new_adrp >> 29) & 3) | (((new_adrp >> 5) & 0x7ffff) << 2)
        if decoded & (1 << 20):
            decoded -= 1 << 21
        if (pc & ~0xfff) + (decoded << 12) + ((new_add >> 10) & 0xfff) != target:
            raise SystemExit(f'failed to encode reference at {pc:#x}')
        changes.append({'type': 'address_reference', 'pc': hex(pc), 'old_target': hex(old_target),
                        'target': hex(target), 'old_words': [hex(adrp), hex(add)],
                        'new_words': [hex(new_adrp), hex(new_add)]})

    redirect_pair(0xf29cec, b'https://%s', address_of(main_offset))
    redirect_pair(0xf2a7a8, b'https://%s', address_of(main_offset))
    redirect_pair(0xf90168, b'https://%s/account/ws', address_of(skynet))
    redirect_pair(0x1ed8f84, b'http://skynet.radiance.thatgamecompany.com/', address_of(main_offset))
    if len(library) != len(original):
        raise SystemExit('library size changed')

    apk = bytearray(source_bytes)
    name_length, extra_length = struct.unpack_from('<HH', apk, entry.header_offset + 26)
    content_offset = entry.header_offset + 30 + name_length + extra_length
    if content_offset % 16384 != 0:
        raise SystemExit('libBootloader.so data is not ZIP-aligned')
    apk[content_offset:content_offset + entry.file_size] = library
    crc = zlib.crc32(library) & 0xffffffff
    struct.pack_into('<I', apk, entry.header_offset + 14, crc)
    eocd = apk.rfind(b'PK\x05\x06')
    position = struct.unpack_from('<I', apk, eocd + 16)[0]
    count = struct.unpack_from('<H', apk, eocd + 10)[0]
    for _ in range(count):
        if apk[position:position + 4] != b'PK\x01\x02':
            raise SystemExit('invalid ZIP central directory')
        nlen, elen, clen = struct.unpack_from('<HHH', apk, position + 28)
        if bytes(apk[position + 46:position + 46 + nlen]) == entry.filename.encode():
            struct.pack_into('<I', apk, position + 16, crc)
            break
        position += 46 + nlen + elen + clen
    else:
        raise SystemExit('libBootloader.so central directory entry missing')

    if output.resolve() == source.resolve():
        raise SystemExit('--output must differ from --source')
    output.write_bytes(apk)
    with zipfile.ZipFile(output) as archive:
        if archive.testzip() is not None or archive.read(entry.filename) != library:
            raise SystemExit('output APK verification failed')
    report = {
        'source_sha256': source_hash,
        'output_sha256': hashlib.sha256(apk).hexdigest(),
        'library_data_offset': content_offset,
        'changes': changes,
    }
    output.with_suffix('.audit.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
