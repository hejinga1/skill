"""AVI container/frame completeness checks, not codec decoding or playback proof."""
import struct


def chunks(data):
    offset = 0
    while offset < len(data):
        if offset + 8 > len(data):
            raise ValueError('Truncated AVI chunk header')
        tag, size = struct.unpack_from('<4sI', data, offset)
        end = offset + 8 + size
        padded = end + (size & 1)
        if padded > len(data):
            raise ValueError('Truncated AVI chunk payload or padding')
        yield tag, data[offset+8:end]
        offset = padded


def frames(data, counts, streams, depth=0):
    if depth > 8:
        raise ValueError('AVI recording lists are too deeply nested')
    for tag, payload in chunks(data):
        if tag == b'LIST':
            if len(payload) < 4:
                raise ValueError('Incomplete AVI list')
            frames(payload[4:], counts, streams, depth+1)
        elif len(tag) == 4 and tag[:2] in streams and tag[2:] in (b'db', b'dc'):
            if not payload:
                raise ValueError('Empty AVI video frame')
            minimum = streams[tag[:2]]['minimum']
            if minimum and len(payload) < minimum:
                raise ValueError('Uncompressed AVI frame is incomplete')
            counts[tag[:2]] = counts.get(tag[:2], 0) + 1


def verify_avi(data):
    lists = []
    offset = 0
    while offset < len(data):
        if offset+12 > len(data) or data[offset:offset+4] != b'RIFF':
            raise ValueError('Embedded animation is not a complete RIFF AVI')
        size = struct.unpack_from('<I', data, offset+4)[0]
        end = offset+8+size
        if size < 4 or end+(size&1) > len(data) or data[offset+8:offset+12] != (b'AVI ' if offset == 0 else b'AVIX'):
            raise ValueError('AVI RIFF size/form is invalid')
        lists.extend(chunks(data[offset+12:end]))
        offset = end + (size & 1)
    headers = [payload[4:] for tag,payload in lists if tag == b'LIST' and payload[:4] == b'hdrl']
    movies = [payload[4:] for tag,payload in lists if tag == b'LIST' and payload[:4] == b'movi']
    if len(headers) != 1 or not movies:
        raise ValueError('AVI header/movie lists are missing')
    header = list(chunks(headers[0]))
    main = [p for t,p in header if t == b'avih']
    if len(main) != 1 or len(main[0]) < 56:
        raise ValueError('AVI main header is incomplete')
    info = struct.unpack_from('<14I', main[0])
    if not all(info[i] for i in (0,4,6,8,9)):
        raise ValueError('AVI frame/stream/dimension metadata is empty')
    stream_lists = [p[4:] for t,p in header if t == b'LIST' and p[:4] == b'strl']
    if len(stream_lists) != info[6] or len(stream_lists) > 100:
        raise ValueError('AVI stream count is inconsistent')
    streams = {}
    for index, stream in enumerate(stream_lists):
        parts = list(chunks(stream))
        sh = [p for t,p in parts if t == b'strh']
        if len(sh) != 1 or len(sh[0]) < 48:
            raise ValueError('AVI stream header is incomplete')
        if len(sh[0]) < 56 and not (sh[0][:4] == b'vids' and sh[0][4:8] == b'MRLE'):
            raise ValueError('AVI stream header is incomplete')
        if sh[0][:4] != b'vids':
            continue
        scale, rate, length = [struct.unpack_from('<I', sh[0], pos)[0] for pos in (20,24,32)]
        sf = [p for t,p in parts if t == b'strf']
        if not scale or not rate or not length or len(sf) != 1 or len(sf[0]) < 40:
            raise ValueError('AVI video timing/format header is incomplete')
        size,width,height,planes,bits,compression = struct.unpack_from('<IiiHHI', sf[0])
        if size < 40 or size > len(sf[0]) or width <= 0 or not height or planes != 1 or not bits:
            raise ValueError('AVI video dimensions/format are invalid')
        minimum = ((width*bits+31)//32)*4*abs(height) if compression == 0 else 0
        streams[('%02d'%index).encode()] = {'length':length, 'minimum':minimum}
    if not streams:
        raise ValueError('AVI contains no video stream')
    counts = {}
    for movie in movies:
        frames(movie, counts, streams)
    if any(counts.get(key,0) != value['length'] for key,value in streams.items()):
        raise ValueError('AVI declared video frames are incomplete')
    if next(iter(streams.values()))['length'] != info[4]:
        raise ValueError('AVI main/video frame counts disagree')
    return {'video_frames':sum(counts.values())}
