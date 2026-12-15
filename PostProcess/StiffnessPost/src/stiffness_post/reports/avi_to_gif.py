# -*- coding: utf-8 -*-
"""Convert Abaqus MRLE AVI animations to animated GIF without dependencies."""
from __future__ import unicode_literals

import io
import os
import struct


class AviConversionError(RuntimeError):
    pass


def _u16(data, offset):
    return struct.unpack_from("<H", data, offset)[0]


def _u32(data, offset):
    return struct.unpack_from("<I", data, offset)[0]


def _i32(data, offset):
    return struct.unpack_from("<i", data, offset)[0]


def _chunk_data(data, chunk_offset):
    if chunk_offset < 0 or chunk_offset + 8 > len(data):
        raise AviConversionError("Invalid AVI chunk offset.")
    size = _u32(data, chunk_offset + 4)
    start = chunk_offset + 8
    end = start + size
    if end > len(data):
        raise AviConversionError("Truncated AVI chunk.")
    return data[start:end]


def _find_video_headers(data):
    search_from = 0
    while True:
        stream_header_offset = data.find(b"strh", search_from)
        if stream_header_offset < 0:
            raise AviConversionError("AVI video stream header was not found.")
        stream_header = _chunk_data(data, stream_header_offset)
        if len(stream_header) >= 48 and stream_header[:4] == b"vids":
            format_offset = data.find(
                b"strf",
                stream_header_offset + 8 + len(stream_header),
            )
            if format_offset < 0:
                raise AviConversionError("AVI video format header was not found.")
            return stream_header, _chunk_data(data, format_offset)
        search_from = stream_header_offset + 4


def _video_metadata(data):
    stream_header, bitmap_format = _find_video_headers(data)
    if len(bitmap_format) < 40:
        raise AviConversionError("AVI bitmap format header is truncated.")

    header_size = _u32(bitmap_format, 0)
    width = _i32(bitmap_format, 4)
    stored_height = _i32(bitmap_format, 8)
    bit_count = _u16(bitmap_format, 14)
    compression = _u32(bitmap_format, 16)
    colors_used = _u32(bitmap_format, 32)
    handler = stream_header[4:8]
    scale = _u32(stream_header, 20)
    rate = _u32(stream_header, 24)

    if width <= 0 or stored_height == 0:
        raise AviConversionError("AVI has invalid frame dimensions.")
    if bit_count != 8 or (compression != 1 and handler != b"MRLE"):
        raise AviConversionError(
            "Only the Abaqus 8-bit MRLE AVI format is supported "
            "(handler={!r}, compression={}, bit_count={}).".format(
                handler, compression, bit_count
            )
        )
    if header_size < 40 or header_size > len(bitmap_format):
        raise AviConversionError("AVI bitmap header size is invalid.")

    height = abs(stored_height)
    bottom_up = stored_height > 0
    palette_entries = colors_used or 256
    palette_entries = min(256, palette_entries)
    palette_bytes = bitmap_format[header_size:]
    available_entries = len(palette_bytes) // 4
    palette_entries = min(palette_entries, available_entries)
    if palette_entries < 1:
        raise AviConversionError("AVI color palette is missing.")

    palette = bytearray()
    for index in range(palette_entries):
        blue, green, red, _ = struct.unpack_from(
            "BBBB", palette_bytes, index * 4
        )
        palette.extend((red, green, blue))
    while len(palette) < 256 * 3:
        palette.extend((0, 0, 0))

    fps = (float(rate) / float(scale)) if scale and rate else 10.0
    if fps <= 0:
        fps = 10.0
    delay_centiseconds = max(1, int(round(100.0 / fps)))
    return {
        "width": width,
        "height": height,
        "bottom_up": bottom_up,
        "palette": bytes(palette),
        "fps": fps,
        "delay_centiseconds": delay_centiseconds,
    }


def _iter_chunks(data, start, end):
    position = start
    while position + 8 <= end:
        chunk_id = data[position:position + 4]
        size = _u32(data, position + 4)
        payload_start = position + 8
        payload_end = payload_start + size
        if payload_end > end or payload_end > len(data):
            break
        yield chunk_id, payload_start, payload_end
        position = payload_end + (size & 1)


def _iter_video_frames(data, start, end):
    for chunk_id, payload_start, payload_end in _iter_chunks(data, start, end):
        if chunk_id == b"LIST" and payload_start + 4 <= payload_end:
            for frame in _iter_video_frames(data, payload_start + 4, payload_end):
                yield frame
        elif len(chunk_id) == 4 and chunk_id[2:] in (b"dc", b"db"):
            yield data[payload_start:payload_end]


def _movi_range(data):
    position = 12
    for chunk_id, payload_start, payload_end in _iter_chunks(
        data, position, len(data)
    ):
        if chunk_id == b"LIST" and payload_start + 4 <= payload_end:
            if data[payload_start:payload_start + 4] == b"movi":
                return payload_start + 4, payload_end
    movi_offset = data.find(b"movi")
    if movi_offset >= 0:
        index_offset = data.find(b"idx1", movi_offset + 4)
        return movi_offset + 4, index_offset if index_offset >= 0 else len(data)
    raise AviConversionError("AVI movi list was not found.")


def _decode_rle8(encoded, width, height, bottom_up, previous_frame):
    frame = bytearray(previous_frame) if previous_frame is not None else bytearray(width * height)
    x_position = 0
    y_position = height - 1 if bottom_up else 0
    row_step = -1 if bottom_up else 1
    offset = 0
    encoded_length = len(encoded)

    def set_pixel(x_value, y_value, palette_index):
        if 0 <= x_value < width and 0 <= y_value < height:
            frame[y_value * width + x_value] = palette_index

    while offset + 1 < encoded_length:
        count = encoded[offset]
        value = encoded[offset + 1]
        offset += 2
        if count:
            for _ in range(count):
                set_pixel(x_position, y_position, value)
                x_position += 1
            continue

        if value == 0:
            x_position = 0
            y_position += row_step
        elif value == 1:
            break
        elif value == 2:
            if offset + 1 >= encoded_length:
                raise AviConversionError("Truncated MRLE delta command.")
            x_position += encoded[offset]
            y_position += row_step * encoded[offset + 1]
            offset += 2
        else:
            literal_count = value
            if offset + literal_count > encoded_length:
                raise AviConversionError("Truncated MRLE literal command.")
            literal_end = offset + literal_count
            while offset < literal_end:
                set_pixel(x_position, y_position, encoded[offset])
                x_position += 1
                offset += 1
            if literal_count & 1:
                offset += 1
    return frame


def _gif_lzw(indices, minimum_code_size):
    clear_code = 1 << minimum_code_size
    end_code = clear_code + 1
    next_code = end_code + 1
    code_size = minimum_code_size + 1
    dictionary = {}
    packed = bytearray()
    bit_buffer = 0
    bit_count = 0

    def emit(code):
        nonlocal bit_buffer, bit_count
        bit_buffer |= int(code) << bit_count
        bit_count += code_size
        while bit_count >= 8:
            packed.append(bit_buffer & 0xFF)
            bit_buffer >>= 8
            bit_count -= 8

    emit(clear_code)
    if indices:
        prefix = indices[0]
        for value in indices[1:]:
            key = (prefix, value)
            existing = dictionary.get(key)
            if existing is not None:
                prefix = existing
                continue

            emit(prefix)
            if next_code < 4096:
                dictionary[key] = next_code
                next_code += 1
                # GIF decoders add dictionary entries one emitted code behind
                # the encoder. Delay the width change until the first code
                # beyond the current boundary has been allocated.
                if next_code > (1 << code_size) and code_size < 12:
                    code_size += 1
            else:
                emit(clear_code)
                dictionary = {}
                code_size = minimum_code_size + 1
                next_code = end_code + 1
            prefix = value
        emit(prefix)
    emit(end_code)
    if bit_count:
        packed.append(bit_buffer & 0xFF)
    return bytes(packed)


def _write_subblocks(output_file, payload):
    for offset in range(0, len(payload), 255):
        block = payload[offset:offset + 255]
        output_file.write(bytes((len(block),)))
        output_file.write(block)
    output_file.write(b"\x00")


def _riff_chunk(chunk_id, payload):
    padding = b"\x00" if len(payload) & 1 else b""
    return chunk_id + struct.pack("<I", len(payload)) + payload + padding


def _riff_list(list_type, payload):
    return _riff_chunk(b"LIST", list_type + payload)


def convert_mrle_avi_to_mjpeg_avi(avi_path, output_path, quality=88):
    """Convert an Abaqus MRLE AVI to a PowerPoint-friendly MJPEG AVI."""
    try:
        from PIL import Image
    except ImportError:
        raise AviConversionError(
            "Pillow is required to convert MRLE AVI to MJPEG AVI."
        )

    avi_path = os.path.abspath(avi_path)
    output_path = os.path.abspath(output_path)
    with io.open(avi_path, "rb") as avi_file:
        data = avi_file.read()
    if len(data) < 12 or data[:4] != b"RIFF" or data[8:12] != b"AVI ":
        raise AviConversionError("Input is not a valid AVI file: {}".format(avi_path))

    metadata = _video_metadata(data)
    movi_start, movi_end = _movi_range(data)
    width = metadata["width"]
    height = metadata["height"]
    frames = []
    previous_frame = None
    for encoded_frame in _iter_video_frames(data, movi_start, movi_end):
        previous_frame = _decode_rle8(
            encoded_frame,
            width,
            height,
            metadata["bottom_up"],
            previous_frame,
        )
        image = Image.frombytes("P", (width, height), bytes(previous_frame))
        image.putpalette(metadata["palette"])
        frame_file = io.BytesIO()
        image.convert("RGB").save(
            frame_file,
            format="JPEG",
            quality=int(quality),
            progressive=False,
            optimize=False,
            subsampling=1,
        )
        frames.append(frame_file.getvalue())

    if not frames:
        raise AviConversionError("AVI contains no video frames.")

    fps = metadata["fps"]
    rounded_fps = int(round(fps))
    if abs(fps - rounded_fps) < 0.000001 and rounded_fps > 0:
        scale = 1
        rate = rounded_fps
    else:
        scale = 1000
        rate = max(1, int(round(fps * scale)))

    maximum_frame_size = max(len(frame) for frame in frames)
    average_frame_size = float(sum(len(frame) for frame in frames)) / len(frames)
    microseconds_per_frame = max(1, int(round(1000000.0 / fps)))
    maximum_bytes_per_second = max(
        1,
        int(round(average_frame_size * fps)),
    )
    compression = struct.unpack("<I", b"MJPG")[0]

    main_header = struct.pack(
        "<IIIIIIIIII4I",
        microseconds_per_frame,
        maximum_bytes_per_second,
        0,
        0x10,
        len(frames),
        0,
        1,
        maximum_frame_size,
        width,
        height,
        0,
        0,
        0,
        0,
    )
    stream_header = struct.pack(
        "<4s4sIHHIIIIIIIIhhhh",
        b"vids",
        b"MJPG",
        0,
        0,
        0,
        0,
        scale,
        rate,
        0,
        len(frames),
        maximum_frame_size,
        0xFFFFFFFF,
        0,
        0,
        0,
        width,
        height,
    )
    bitmap_header = struct.pack(
        "<IiiHHIIiiII",
        40,
        width,
        height,
        1,
        24,
        compression,
        width * height * 3,
        0,
        0,
        0,
        0,
    )
    header_list = _riff_list(
        b"hdrl",
        _riff_chunk(b"avih", main_header)
        + _riff_list(
            b"strl",
            _riff_chunk(b"strh", stream_header)
            + _riff_chunk(b"strf", bitmap_header),
        ),
    )

    movie_payload = bytearray()
    index_entries = []
    movie_offset = 4
    for frame in frames:
        frame_chunk = _riff_chunk(b"00dc", frame)
        movie_payload.extend(frame_chunk)
        index_entries.append(
            struct.pack(
                "<4sIII",
                b"00dc",
                0x10,
                movie_offset,
                len(frame),
            )
        )
        movie_offset += len(frame_chunk)

    movie_list = _riff_list(b"movi", bytes(movie_payload))
    index_chunk = _riff_chunk(b"idx1", b"".join(index_entries))
    riff_payload = b"AVI " + header_list + movie_list + index_chunk
    temporary_path = output_path + ".tmp"
    output_directory = os.path.dirname(output_path)
    if output_directory and not os.path.isdir(output_directory):
        os.makedirs(output_directory)
    try:
        with io.open(temporary_path, "wb") as output_file:
            output_file.write(b"RIFF")
            output_file.write(struct.pack("<I", len(riff_payload)))
            output_file.write(riff_payload)
        if os.path.isfile(output_path):
            os.remove(output_path)
        os.replace(temporary_path, output_path)
    except Exception:
        if os.path.isfile(temporary_path):
            os.remove(temporary_path)
        raise

    return {
        "frame_count": len(frames),
        "width": width,
        "height": height,
        "fps": fps,
        "output": output_path,
    }


def convert_mrle_avi_to_gif(avi_path, gif_path):
    """Convert an Abaqus MRLE AVI to an animated GIF.

    Returns a dictionary containing frame_count, width, height, fps and output.
    """
    avi_path = os.path.abspath(avi_path)
    gif_path = os.path.abspath(gif_path)
    with io.open(avi_path, "rb") as avi_file:
        data = avi_file.read()
    if len(data) < 12 or data[:4] != b"RIFF" or data[8:12] != b"AVI ":
        raise AviConversionError("Input is not a valid AVI file: {}".format(avi_path))

    metadata = _video_metadata(data)
    movi_start, movi_end = _movi_range(data)
    temporary_path = gif_path + ".tmp"
    output_directory = os.path.dirname(gif_path)
    if output_directory and not os.path.isdir(output_directory):
        os.makedirs(output_directory)

    frame_count = 0
    previous_frame = None
    try:
        with io.open(temporary_path, "wb") as output_file:
            output_file.write(b"GIF89a")
            output_file.write(struct.pack("<HH", metadata["width"], metadata["height"]))
            output_file.write(bytes((0xF7, 0, 0)))
            output_file.write(metadata["palette"])
            output_file.write(b"!\xFF\x0BNETSCAPE2.0\x03\x01\x00\x00\x00")

            for encoded_frame in _iter_video_frames(data, movi_start, movi_end):
                previous_frame = _decode_rle8(
                    encoded_frame,
                    metadata["width"],
                    metadata["height"],
                    metadata["bottom_up"],
                    previous_frame,
                )
                output_file.write(b"!\xF9\x04\x04")
                output_file.write(struct.pack("<H", metadata["delay_centiseconds"]))
                output_file.write(b"\x00\x00")
                output_file.write(b",")
                output_file.write(
                    struct.pack(
                        "<HHHHB",
                        0,
                        0,
                        metadata["width"],
                        metadata["height"],
                        0,
                    )
                )
                output_file.write(b"\x08")
                _write_subblocks(output_file, _gif_lzw(previous_frame, 8))
                frame_count += 1

            if frame_count == 0:
                raise AviConversionError("AVI contains no video frames.")
            output_file.write(b";")

        if os.path.isfile(gif_path):
            os.remove(gif_path)
        os.replace(temporary_path, gif_path)
    except Exception:
        if os.path.isfile(temporary_path):
            os.remove(temporary_path)
        raise

    return {
        "frame_count": frame_count,
        "width": metadata["width"],
        "height": metadata["height"],
        "fps": metadata["fps"],
        "output": gif_path,
    }
