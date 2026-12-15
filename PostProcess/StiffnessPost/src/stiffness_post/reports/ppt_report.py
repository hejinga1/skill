# -*- coding: utf-8 -*-
from __future__ import unicode_literals

import datetime
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
import xml.etree.ElementTree as ET

try:
    from .avi_to_gif import (
        convert_mrle_avi_to_gif,
        convert_mrle_avi_to_mjpeg_avi,
    )
except (ImportError, ValueError):
    from avi_to_gif import (
        convert_mrle_avi_to_gif,
        convert_mrle_avi_to_mjpeg_avi,
    )


_DIRECTION_RE = re.compile(
    r"^(.*?)(?:[-_\s]+)(FRONT|BOTTOM|BOTTM|BACK)(?=$|[-_\s]+)(.*)$",
    re.IGNORECASE,
)
_PRESENTATION_NS = (
    "http://schemas.openxmlformats.org/presentationml/2006/main"
)
_DRAWING_NS = (
    "http://schemas.openxmlformats.org/drawingml/2006/main"
)
_RELATIONSHIP_NS = (
    "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
)
_PACKAGE_RELATIONSHIP_NS = (
    "http://schemas.openxmlformats.org/package/2006/relationships"
)
_POWERPOINT_2010_NS = (
    "http://schemas.microsoft.com/office/powerpoint/2010/main"
)
_CONTENT_TYPES_NS = (
    "http://schemas.openxmlformats.org/package/2006/content-types"
)

ET.register_namespace("a", _DRAWING_NS)
ET.register_namespace("p", _PRESENTATION_NS)
ET.register_namespace("r", _RELATIONSHIP_NS)
ET.register_namespace("p14", _POWERPOINT_2010_NS)


def _hidden_subprocess_kwargs():
    if os.name != "nt":
        return {}
    startupinfo = subprocess.STARTUPINFO()
    startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startupinfo.wShowWindow = subprocess.SW_HIDE
    return {
        "startupinfo": startupinfo,
        "creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0),
    }


def _format_number(value):
    if value is None or value == "":
        return ""
    try:
        text = "{:.2f}".format(float(value))
        return text.rstrip("0").rstrip(".")
    except (TypeError, ValueError):
        return str(value)


def _format_integer(value):
    if value is None or value == "":
        return ""
    try:
        return "{:.0f}".format(float(value))
    except (TypeError, ValueError):
        return str(value)


def _direction_and_base(odb_name):
    stem = os.path.splitext(os.path.basename(str(odb_name or "")))[0]
    match = _DIRECTION_RE.match(stem)
    if not match:
        return stem, "untagged"
    suffix = match.group(2).upper()
    direction = "front" if suffix == "FRONT" else "reverse"
    prefix = match.group(1).rstrip("-_ ")
    trailing = match.group(3).lstrip("-_ ")
    base_name = prefix
    if trailing:
        base_name = "{}_{}".format(prefix, trailing) if prefix else trailing
    return base_name, direction


def _report_entry(item):
    summary = item.get("result", {}).get("summary", {})
    odb_name = summary.get("odb_name") or item.get("filename") or ""
    animation_file = summary.get("animation_file") or ""
    animation_fallback_file = summary.get("animation_fallback_file") or ""
    reverse_animation_file = summary.get("reverse_animation_file") or ""
    reverse_animation_fallback_file = (
        summary.get("reverse_animation_fallback_file") or ""
    )
    return {
        "odb_name": os.path.splitext(os.path.basename(str(odb_name)))[0],
        "cracking_limit_force": _format_integer(
            summary.get("cracking_limit_force_n")
        ),
        "stiffness": _format_integer(summary.get("stiffness")),
        "animation_file": os.path.abspath(animation_file) if animation_file else "",
        "animation_fallback_file": (
            os.path.abspath(animation_fallback_file)
            if animation_fallback_file else ""
        ),
        "reverse_animation_file": (
            os.path.abspath(reverse_animation_file)
            if reverse_animation_file else ""
        ),
        "reverse_animation_fallback_file": (
            os.path.abspath(reverse_animation_fallback_file)
            if reverse_animation_fallback_file else ""
        ),
    }


def group_results(results):
    successful = [item for item in results if item.get("success")]
    parsed = []
    for position, item in enumerate(successful):
        entry = _report_entry(item)
        base_name, direction = _direction_and_base(entry["odb_name"])
        parsed.append((position, base_name, direction, entry))

    all_untagged = bool(parsed) and all(row[2] == "untagged" for row in parsed)
    groups = []
    by_key = {}
    for _, base_name, direction, entry in parsed:
        if all_untagged:
            groups.append({
                "base_name": entry["odb_name"],
                "front": entry,
                "reverse": None,
            })
            continue

        key = base_name.lower()
        group = by_key.get(key)
        if group is None:
            group = {"base_name": base_name, "front": None, "reverse": None}
            groups.append(group)
            by_key[key] = group
        target = "front" if direction in ("front", "untagged") else "reverse"
        if group[target] is None:
            group[target] = entry
        else:
            # Duplicate suffixes remain visible as separate, order-preserving groups.
            duplicate = {"base_name": base_name, "front": None, "reverse": None}
            duplicate[target] = entry
            groups.append(duplicate)

    return groups, all_untagged


def animation_groups(results):
    groups = []
    for item in results:
        if not item.get("success"):
            continue
        entry = _report_entry(item)
        front = dict(entry)
        reverse = dict(entry)
        reverse["animation_file"] = entry.get("reverse_animation_file") or ""
        reverse["animation_fallback_file"] = (
            entry.get("reverse_animation_fallback_file") or ""
        )
        groups.append({
            "base_name": entry["odb_name"],
            "front": front,
            "reverse": reverse if reverse["animation_file"] else None,
        })
    return groups


def _runtime_paths():
    node = os.environ.get("RUNTIME_NODE", "")
    modules = os.environ.get("RUNTIME_NODE_MODULES", "")
    if os.path.isfile(node) and os.path.isdir(modules):
        return node, modules

    user_profile = os.environ.get("USERPROFILE", "")
    runtime_root = os.path.join(
        user_profile,
        ".cache",
        "codex-runtimes",
        "codex-primary-runtime",
        "dependencies",
    )
    candidate_node = os.path.join(runtime_root, "node", "bin", "node.exe")
    candidate_modules = os.path.join(runtime_root, "node", "node_modules")
    if os.path.isfile(candidate_node) and os.path.isdir(candidate_modules):
        return candidate_node, candidate_modules

    system_node = shutil.which("node")
    local_modules = os.path.join(os.path.dirname(__file__), "node_modules")
    if system_node and os.path.isdir(local_modules):
        return system_node, local_modules
    raise RuntimeError(
        "未找到PPT生成运行环境。请保留Codex运行依赖，或在程序目录配置Node和node_modules。"
    )


def _program_and_resource_directories():
    if getattr(sys, "frozen", False):
        program_dir = os.path.dirname(os.path.abspath(sys.executable))
        resource_root = getattr(sys, "_MEIPASS", program_dir)
        nested_resource_dir = os.path.join(
            resource_root,
            "features",
            "stiffness",
        )
        resource_dir = (
            nested_resource_dir
            if os.path.isdir(nested_resource_dir)
            else resource_root
        )
        return program_dir, resource_dir
    module_dir = os.path.dirname(os.path.abspath(__file__))
    return module_dir, module_dir


def _first_existing_file(*paths):
    for path_value in paths:
        if path_value and os.path.isfile(path_value):
            return path_value
    return ""


def _prepare_powerpoint_animations(groups):
    log_lines = []
    generated_fallbacks = []
    for group in groups:
        for direction in ("front", "reverse"):
            entry = group.get(direction)
            if not entry:
                continue
            animation_path = entry.get("animation_file") or ""
            if not animation_path:
                continue
            animation_path = os.path.abspath(animation_path)
            extension = os.path.splitext(animation_path)[1].lower()
            if extension not in (".avi", ".gif"):
                log_lines.append(
                    "ANIMATION SKIPPED: unsupported file type {}".format(animation_path)
                )
                continue
            log_lines.append(
                "ANIMATION KEPT FOR DIRECT POWERPOINT INSERT: {} ({})".format(
                    animation_path,
                    extension[1:].upper(),
                )
            )
            if extension == ".avi":
                gif_handle, fallback_path = tempfile.mkstemp(
                    prefix="abaqus_ppt_",
                    suffix=".gif",
                )
                os.close(gif_handle)
                os.remove(fallback_path)
                try:
                    converted = convert_mrle_avi_to_gif(animation_path, fallback_path)
                    entry["animation_fallback_file"] = fallback_path
                    generated_fallbacks.append(fallback_path)
                    log_lines.append(
                        "ANIMATION FALLBACK READY: {} ({} frames, {}x{}, {:.3g} fps)".format(
                            fallback_path,
                            converted["frame_count"],
                            converted["width"],
                            converted["height"],
                            converted["fps"],
                        )
                    )
                except Exception as error:
                    log_lines.append(
                        "ANIMATION FALLBACK UNAVAILABLE: {} ({})".format(
                            animation_path,
                            error,
                        )
                    )
                avi_handle, powerpoint_avi_path = tempfile.mkstemp(
                    prefix="abaqus_ppt_",
                    suffix=".avi",
                )
                os.close(avi_handle)
                os.remove(powerpoint_avi_path)
                try:
                    converted = convert_mrle_avi_to_mjpeg_avi(
                        animation_path,
                        powerpoint_avi_path,
                    )
                    entry["animation_powerpoint_file"] = powerpoint_avi_path
                    generated_fallbacks.append(powerpoint_avi_path)
                    log_lines.append(
                        "POWERPOINT AVI READY: {} ({} frames, {}x{}, {:.3g} fps)".format(
                            powerpoint_avi_path,
                            converted["frame_count"],
                            converted["width"],
                            converted["height"],
                            converted["fps"],
                        )
                    )
                except Exception as error:
                    entry["animation_powerpoint_file"] = animation_path
                    log_lines.append(
                        "POWERPOINT AVI CONVERSION UNAVAILABLE: {} ({})".format(
                            animation_path,
                            error,
                        )
                    )
    return log_lines, generated_fallbacks


def _qualified(namespace, local_name):
    return "{{{}}}{}".format(namespace, local_name)


def _next_relationship_id(relationships):
    used = set()
    for relationship in relationships:
        relationship_id = relationship.get("Id", "")
        match = re.match(r"rId(\d+)$", relationship_id)
        if match:
            used.add(int(match.group(1)))
    value = 1
    while value in used:
        value += 1
    return "rId{}".format(value)


def _add_relationship(relationships, relationship_type, target):
    relationship_id = _next_relationship_id(relationships)
    relationship = ET.SubElement(
        relationships,
        _qualified(_PACKAGE_RELATIONSHIP_NS, "Relationship"),
    )
    relationship.set("Id", relationship_id)
    relationship.set("Type", relationship_type)
    relationship.set("Target", target)
    return relationship_id


def _find_picture_by_name(slide_root, picture_name):
    for picture in slide_root.findall(
        ".//{}".format(_qualified(_PRESENTATION_NS, "pic"))
    ):
        properties = picture.find(
            "./{}/{}".format(
                _qualified(_PRESENTATION_NS, "nvPicPr"),
                _qualified(_PRESENTATION_NS, "cNvPr"),
            )
        )
        if properties is not None and properties.get("name") == picture_name:
            return picture
    return None


def _upgrade_picture_to_video(
    slide_root,
    relationships,
    picture,
    media_target,
):
    non_visual_picture = picture.find(
        "./{}".format(_qualified(_PRESENTATION_NS, "nvPicPr"))
    )
    common_properties = non_visual_picture.find(
        "./{}".format(_qualified(_PRESENTATION_NS, "cNvPr"))
    )
    shape_id = common_properties.get("id")
    if non_visual_picture.find(
        ".//{}".format(_qualified(_DRAWING_NS, "videoFile"))
    ) is not None:
        return "", shape_id

    hyperlink = common_properties.find(
        "./{}".format(_qualified(_DRAWING_NS, "hlinkClick"))
    )
    if hyperlink is None:
        hyperlink = ET.Element(_qualified(_DRAWING_NS, "hlinkClick"))
        hyperlink.set(_qualified(_RELATIONSHIP_NS, "id"), "")
        hyperlink.set("action", "ppaction://media")
        common_properties.insert(0, hyperlink)

    video_relationship_id = _add_relationship(
        relationships,
        "http://schemas.openxmlformats.org/officeDocument/2006/relationships/video",
        media_target,
    )
    media_relationship_id = _add_relationship(
        relationships,
        "http://schemas.microsoft.com/office/2007/relationships/media",
        media_target,
    )
    non_visual_properties = non_visual_picture.find(
        "./{}".format(_qualified(_PRESENTATION_NS, "nvPr"))
    )
    video_file = ET.SubElement(
        non_visual_properties,
        _qualified(_DRAWING_NS, "videoFile"),
    )
    video_file.set(
        _qualified(_RELATIONSHIP_NS, "link"),
        video_relationship_id,
    )
    extension_list = ET.SubElement(
        non_visual_properties,
        _qualified(_PRESENTATION_NS, "extLst"),
    )
    extension = ET.SubElement(
        extension_list,
        _qualified(_PRESENTATION_NS, "ext"),
    )
    extension.set("uri", "{DAA4B4D4-6D71-4841-9C94-3DE7FCFB9230}")
    media = ET.SubElement(
        extension,
        _qualified(_POWERPOINT_2010_NS, "media"),
    )
    media.set(
        _qualified(_RELATIONSHIP_NS, "embed"),
        media_relationship_id,
    )
    return media_relationship_id, shape_id


def _add_target_condition(parent, event_name, shape_id):
    condition = ET.SubElement(
        parent,
        _qualified(_PRESENTATION_NS, "cond"),
    )
    condition.set("evt", event_name)
    condition.set("delay", "0")
    target = ET.SubElement(
        condition,
        _qualified(_PRESENTATION_NS, "tgtEl"),
    )
    shape_target = ET.SubElement(
        target,
        _qualified(_PRESENTATION_NS, "spTgt"),
    )
    shape_target.set("spid", str(shape_id))


def _build_media_timing(slide_root, shape_ids):
    if not shape_ids:
        return
    existing_timing = slide_root.find(
        "./{}".format(_qualified(_PRESENTATION_NS, "timing"))
    )
    if existing_timing is not None:
        return

    timing = ET.SubElement(
        slide_root,
        _qualified(_PRESENTATION_NS, "timing"),
    )
    time_node_list = ET.SubElement(
        timing,
        _qualified(_PRESENTATION_NS, "tnLst"),
    )
    root_parallel = ET.SubElement(
        time_node_list,
        _qualified(_PRESENTATION_NS, "par"),
    )
    root_time_node = ET.SubElement(
        root_parallel,
        _qualified(_PRESENTATION_NS, "cTn"),
    )
    root_time_node.set("id", "1")
    root_time_node.set("dur", "indefinite")
    root_time_node.set("restart", "never")
    root_time_node.set("nodeType", "tmRoot")
    root_children = ET.SubElement(
        root_time_node,
        _qualified(_PRESENTATION_NS, "childTnLst"),
    )
    next_id = 2

    for shape_id in shape_ids:
        sequence = ET.SubElement(
            root_children,
            _qualified(_PRESENTATION_NS, "seq"),
        )
        sequence.set("concurrent", "1")
        sequence.set("nextAc", "seek")
        sequence_time = ET.SubElement(
            sequence,
            _qualified(_PRESENTATION_NS, "cTn"),
        )
        sequence_time.set("id", str(next_id))
        next_id += 1
        sequence_time.set("restart", "whenNotActive")
        sequence_time.set("fill", "hold")
        sequence_time.set("evtFilter", "cancelBubble")
        sequence_time.set("nodeType", "interactiveSeq")
        start_conditions = ET.SubElement(
            sequence_time,
            _qualified(_PRESENTATION_NS, "stCondLst"),
        )
        _add_target_condition(start_conditions, "onClick", shape_id)
        end_sync = ET.SubElement(
            sequence_time,
            _qualified(_PRESENTATION_NS, "endSync"),
        )
        end_sync.set("evt", "end")
        end_sync.set("delay", "0")
        return_node = ET.SubElement(
            end_sync,
            _qualified(_PRESENTATION_NS, "rtn"),
        )
        return_node.set("val", "all")

        sequence_children = ET.SubElement(
            sequence_time,
            _qualified(_PRESENTATION_NS, "childTnLst"),
        )
        current_parent = sequence_children
        for _ in range(2):
            parallel = ET.SubElement(
                current_parent,
                _qualified(_PRESENTATION_NS, "par"),
            )
            current_time = ET.SubElement(
                parallel,
                _qualified(_PRESENTATION_NS, "cTn"),
            )
            current_time.set("id", str(next_id))
            next_id += 1
            current_time.set("fill", "hold")
            conditions = ET.SubElement(
                current_time,
                _qualified(_PRESENTATION_NS, "stCondLst"),
            )
            condition = ET.SubElement(
                conditions,
                _qualified(_PRESENTATION_NS, "cond"),
            )
            condition.set("delay", "0")
            current_parent = ET.SubElement(
                current_time,
                _qualified(_PRESENTATION_NS, "childTnLst"),
            )

        effect_parallel = ET.SubElement(
            current_parent,
            _qualified(_PRESENTATION_NS, "par"),
        )
        effect_time = ET.SubElement(
            effect_parallel,
            _qualified(_PRESENTATION_NS, "cTn"),
        )
        effect_time.set("id", str(next_id))
        next_id += 1
        effect_time.set("presetID", "2")
        effect_time.set("presetClass", "mediacall")
        effect_time.set("presetSubtype", "0")
        effect_time.set("fill", "hold")
        effect_time.set("nodeType", "clickEffect")
        conditions = ET.SubElement(
            effect_time,
            _qualified(_PRESENTATION_NS, "stCondLst"),
        )
        condition = ET.SubElement(
            conditions,
            _qualified(_PRESENTATION_NS, "cond"),
        )
        condition.set("delay", "0")
        effect_children = ET.SubElement(
            effect_time,
            _qualified(_PRESENTATION_NS, "childTnLst"),
        )
        command = ET.SubElement(
            effect_children,
            _qualified(_PRESENTATION_NS, "cmd"),
        )
        command.set("type", "call")
        command.set("cmd", "togglePause")
        behavior = ET.SubElement(
            command,
            _qualified(_PRESENTATION_NS, "cBhvr"),
        )
        behavior.set("additive", "base")
        behavior_time = ET.SubElement(
            behavior,
            _qualified(_PRESENTATION_NS, "cTn"),
        )
        behavior_time.set("id", str(next_id))
        next_id += 1
        behavior_time.set("dur", "1")
        behavior_time.set("fill", "hold")
        behavior_target = ET.SubElement(
            behavior,
            _qualified(_PRESENTATION_NS, "tgtEl"),
        )
        shape_target = ET.SubElement(
            behavior_target,
            _qualified(_PRESENTATION_NS, "spTgt"),
        )
        shape_target.set("spid", str(shape_id))

        next_conditions = ET.SubElement(
            sequence,
            _qualified(_PRESENTATION_NS, "nextCondLst"),
        )
        _add_target_condition(next_conditions, "onClick", shape_id)

    for shape_id in shape_ids:
        video = ET.SubElement(
            root_children,
            _qualified(_PRESENTATION_NS, "video"),
        )
        media_node = ET.SubElement(
            video,
            _qualified(_PRESENTATION_NS, "cMediaNode"),
        )
        media_time = ET.SubElement(
            media_node,
            _qualified(_PRESENTATION_NS, "cTn"),
        )
        media_time.set("id", str(next_id))
        next_id += 1
        media_time.set("fill", "hold")
        media_time.set("display", "1")
        conditions = ET.SubElement(
            media_time,
            _qualified(_PRESENTATION_NS, "stCondLst"),
        )
        condition = ET.SubElement(
            conditions,
            _qualified(_PRESENTATION_NS, "cond"),
        )
        condition.set("delay", "indefinite")
        target = ET.SubElement(
            media_node,
            _qualified(_PRESENTATION_NS, "tgtEl"),
        )
        shape_target = ET.SubElement(
            target,
            _qualified(_PRESENTATION_NS, "spTgt"),
        )
        shape_target.set("spid", str(shape_id))


def _ensure_avi_content_type(content_types_root):
    for default in content_types_root.findall(
        "./{}".format(_qualified(_CONTENT_TYPES_NS, "Default"))
    ):
        if default.get("Extension", "").lower() == "avi":
            return
    default = ET.SubElement(
        content_types_root,
        _qualified(_CONTENT_TYPES_NS, "Default"),
    )
    default.set("Extension", "avi")
    default.set("ContentType", "video/avi")


def _embed_powerpoint_avi(output_path, groups):
    replacements = {}
    embedded_count = 0
    with zipfile.ZipFile(output_path, "r") as source:
        package_files = {
            item.filename: source.read(item.filename)
            for item in source.infolist()
        }

    content_types = ET.fromstring(package_files["[Content_Types].xml"])
    _ensure_avi_content_type(content_types)
    package_files["[Content_Types].xml"] = ET.tostring(
        content_types,
        encoding="utf-8",
        xml_declaration=True,
    )

    for group_index, group in enumerate(groups):
        slide_number = group_index + 3
        slide_path = "ppt/slides/slide{}.xml".format(slide_number)
        relationship_path = (
            "ppt/slides/_rels/slide{}.xml.rels".format(slide_number)
        )
        if slide_path not in package_files or relationship_path not in package_files:
            continue
        slide_root = ET.fromstring(package_files[slide_path])
        relationships = ET.fromstring(package_files[relationship_path])
        shape_ids = []
        for direction, suffix in (("front", "FRONT"), ("reverse", "REVERSE")):
            entry = group.get(direction)
            if not entry:
                continue
            media_path = (
                entry.get("animation_powerpoint_file")
                or entry.get("animation_file")
                or ""
            )
            if not media_path or not os.path.isfile(media_path):
                continue
            picture_name = "{}-{}".format(group.get("base_name", ""), suffix)
            picture = _find_picture_by_name(slide_root, picture_name)
            if picture is None:
                continue
            media_name = "abaqus_animation_{}_{}.avi".format(
                slide_number,
                suffix.lower(),
            )
            media_package_path = "ppt/media/{}".format(media_name)
            relationship_target = "../media/{}".format(media_name)
            relationship_id, shape_id = _upgrade_picture_to_video(
                slide_root,
                relationships,
                picture,
                relationship_target,
            )
            if not relationship_id:
                continue
            with io.open(media_path, "rb") as media_file:
                package_files[media_package_path] = media_file.read()
            shape_ids.append(shape_id)
            embedded_count += 1

        if shape_ids:
            _build_media_timing(slide_root, shape_ids)
            replacements[slide_path] = ET.tostring(
                slide_root,
                encoding="utf-8",
                xml_declaration=True,
            )
            replacements[relationship_path] = ET.tostring(
                relationships,
                encoding="utf-8",
                xml_declaration=True,
            )

    if embedded_count == 0:
        return 0
    package_files.update(replacements)
    temporary_path = output_path + ".tmp"
    try:
        with zipfile.ZipFile(
            temporary_path,
            "w",
            compression=zipfile.ZIP_DEFLATED,
        ) as target:
            for file_name, payload in package_files.items():
                target.writestr(file_name, payload)
        os.replace(temporary_path, output_path)
    finally:
        if os.path.isfile(temporary_path):
            os.remove(temporary_path)
    return embedded_count


def generate_ppt_report(results, batch_outpath, template_path=None):
    summary_groups, all_untagged = group_results(results)
    groups = animation_groups(results)
    log_lines, generated_fallbacks = _prepare_powerpoint_animations(groups)
    if not groups:
        raise RuntimeError("没有成功的ODB结果，无法生成PPT报告。")

    program_dir, resource_dir = _program_and_resource_directories()
    if not template_path:
        template_path = _first_existing_file(
            os.path.join(program_dir, "三杆弯模板.pptx"),
            os.path.join(resource_dir, "三杆弯模板.pptx"),
        )
    if not os.path.isfile(template_path):
        raise RuntimeError("未找到三杆弯模板.pptx：{}".format(template_path))

    output_path = os.path.join(batch_outpath, "三杆弯仿真报告.pptx")
    failure_log_path = os.path.join(batch_outpath, "PPT生成失败.log")
    config_directory = tempfile.mkdtemp(prefix="abaqus_ppt_report_")
    config_path = os.path.join(config_directory, "config.json")
    config = {
        "template_path": os.path.abspath(template_path),
        "output_path": os.path.abspath(output_path),
        "report_date": datetime.datetime.now().strftime("%Y-%m-%d"),
        "groups": groups,
        "summary_groups": summary_groups,
        "all_untagged": all_untagged,
    }
    with open(config_path, "w", encoding="utf-8") as config_file:
        json.dump(config, config_file, ensure_ascii=False, indent=2)

    builder_path = _first_existing_file(
        os.path.join(program_dir, "ppt_report_builder.mjs"),
        os.path.join(resource_dir, "ppt_report_builder.mjs"),
    )
    media_script = _first_existing_file(
        os.path.join(program_dir, "ppt_report_media.ps1"),
        os.path.join(resource_dir, "ppt_report_media.ps1"),
    )
    offline_script = _first_existing_file(
        os.path.join(program_dir, "ppt_report_offline.ps1"),
        os.path.join(resource_dir, "ppt_report_offline.ps1"),
    )

    def run_command(command, environment=None):
        completed = subprocess.run(
            command,
            cwd=batch_outpath,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=environment or os.environ.copy(),
            shell=False,
            **_hidden_subprocess_kwargs()
        )
        log_lines.append("COMMAND: {}".format(subprocess.list2cmdline(command)))
        log_lines.append(completed.stdout or "")
        log_lines.append(completed.stderr or "")
        return completed

    try:
        try:
            node, node_modules = _runtime_paths()
            if not builder_path or not media_script:
                raise RuntimeError("在线PPT报告脚本不完整。")
            environment = os.environ.copy()
            environment["RUNTIME_NODE_MODULES"] = node_modules
            builder_command = [node, builder_path, config_path]
            completed = run_command(builder_command, environment)
            builder_completed = (
                os.path.isfile(output_path) and os.path.getsize(output_path) > 0
            )
            if completed.returncode != 0 and not builder_completed:
                raise RuntimeError(
                    "模板生成器退出码：{}".format(completed.returncode)
                )
            media_command = [
                "powershell.exe", "-Sta", "-NoProfile", "-ExecutionPolicy",
                "Bypass", "-File", media_script, "-ConfigPath", config_path,
            ]
            completed = run_command(media_command)
            if completed.returncode != 0:
                raise RuntimeError(
                    "动画嵌入脚本退出码：{}".format(completed.returncode)
                )
        except Exception as primary_error:
            log_lines.append(
                "PRIMARY BUILDER FAILED; USING OFFLINE POWERPOINT FALLBACK: "
                + str(primary_error)
            )
            if not offline_script:
                raise RuntimeError(
                    "PPT生成环境不可用，且离线脚本缺失：{}".format(
                        primary_error
                    )
                )
            offline_command = [
                "powershell.exe", "-Sta", "-NoProfile", "-ExecutionPolicy",
                "Bypass", "-File", offline_script, "-ConfigPath", config_path,
            ]
            completed = run_command(offline_command)
            if completed.returncode != 0:
                raise RuntimeError(
                    "离线PPT报告生成失败，退出码{}。".format(
                        completed.returncode
                    )
                )

        if not os.path.isfile(output_path):
            raise RuntimeError("PPT报告命令已结束，但未生成文件。")
        embedded_count = _embed_powerpoint_avi(output_path, groups)
        log_lines.append(
            "POWERPOINT AVI EMBEDDED: {} animation(s)".format(embedded_count)
        )
        if os.path.isfile(failure_log_path):
            os.remove(failure_log_path)
    except Exception as error:
        with open(failure_log_path, "w", encoding="utf-8") as log_file:
            log_file.write("{}\n\n{}".format(error, "\n".join(log_lines)))
        raise RuntimeError(
            "{} 详情见PPT生成失败.log。".format(error)
        )
    finally:
        shutil.rmtree(config_directory, ignore_errors=True)
        for fallback_path in generated_fallbacks:
            try:
                if os.path.isfile(fallback_path):
                    os.remove(fallback_path)
            except OSError:
                pass
    return output_path
