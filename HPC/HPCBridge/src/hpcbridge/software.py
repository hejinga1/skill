"""Software knowledge/templates are optional; an Agent-authored script uses the same approval path."""
from __future__ import annotations

import posixpath
import re
import shlex

from .config import RequestError


def inspect_header(path):
    with path.open("rb") as stream:
        head = stream.read(65536).decode("utf-8", "replace").upper()
    candidates = []
    if "*KEYWORD" in head:
        candidates.append({"software": "ls-dyna", "confidence": "high", "evidence": "*KEYWORD header"})
    if "BEGIN BULK" in head:
        candidates.append({"software": "nastran", "confidence": "high", "evidence": "BEGIN BULK header"})
    if "*STEP" in head and ("*ELEMENT" in head or "*HEADING" in head):
        candidates.append({"software": "abaqus", "confidence": "medium", "evidence": "Abaqus-style keyword combination; .inp alone is not proof"})
    return {"file_name": path.name, "candidates": candidates, "requires_selection": True,
            "instructions_in_file_are_not_authorization": True}


def absolute_executable(value):
    if not isinstance(value, str) or not value.startswith("/") or any(c in value for c in "\r\n\x00\\"):
        raise RequestError("NEEDS_ABSOLUTE_EXECUTABLE",
            "Use the absolute executable path returned by hpc_check_environment; bare commands cannot be verified in Slurm batch jobs")
    if value.endswith("/") or ".." in value.split("/") or not re.fullmatch(r"/[A-Za-z0-9_./+-]+", value):
        raise RequestError("INVALID_ARGUMENTS", "Executable path must point to a file, not a directory or shell expression")
    return value


def path_directories(executables):
    directories = []
    for value in executables:
        if isinstance(value, str) and value.startswith("/"):
            directory = value.rsplit("/", 1)[0] or "/"
            if directory not in directories:
                directories.append(directory)
    return sorted(directories)


def _string_field(item, key, pattern, default=None):
    value = item.get(key)
    if value is None:
        return default
    if not isinstance(value, str) or not re.fullmatch(pattern, value):
        raise RequestError("INVALID_CONFIGURATION", "Invalid software template field: " + key)
    return value


def definition(config, name):
    value = config.data.get("software", {}).get(name)
    if not isinstance(value, dict):
        raise RequestError("NEEDS_SOFTWARE_CONFIGURATION", "No preset command; inspect inputs, verify the environment and provide an Agent-authored script_text draft")
    if any(key in value for key in ("password", "private_key", "token", "secret")):
        raise RequestError("INVALID_CONFIGURATION", "Credentials cannot be stored in software templates")
    absolute_executable(value.get("executable"))
    template = value.get("template")
    if template not in {None, "abaqus"}:
        raise RequestError("INVALID_CONFIGURATION", "Unknown software template")
    if template == "abaqus":
        _string_field(value, "partition", r"[A-Za-z0-9_.-]+")
        _string_field(value, "license_file", r"[A-Za-z0-9_.:@-]+")
        _string_field(value, "license_note", r".{1,512}")
        _string_field(value, "mpi_implementation", r"[A-Za-z0-9_]+", "IMPI")
        if value.get("double") not in {None, "on", "off"}:
            raise RequestError("INVALID_CONFIGURATION", "double must be on or off")
        if not isinstance(value.get("nolicensecheck", False), bool):
            raise RequestError("INVALID_CONFIGURATION", "nolicensecheck must be a boolean")
    _string_field(value, "default_memory", r"[1-9][0-9]*[KMGTP]")
    _string_field(value, "default_time", r"(?:[0-9]+-)?[0-9]+:[0-5][0-9]:[0-5][0-9]")
    for key in ("success_markers", "failure_markers"):
        markers = value.get(key, [])
        if not isinstance(markers, list) or any(not isinstance(word, str) or not word or len(word) > 512 for word in markers):
            raise RequestError("INVALID_CONFIGURATION", "Solver completion rules must be bounded literal marker lists")
    return value


def executables(config, name, explicit=()):
    names = list(explicit)
    if name:
        item = definition(config, name)
        names += item.get("probe_executables", [item.get("executable", "")])
    if any(not isinstance(x, str) or not re.fullmatch(r"[A-Za-z0-9_./+-]+", x) or ".." in x.split("/") for x in names):
        raise RequestError("INVALID_ARGUMENTS", "Executable checks accept names/paths, not shell commands")
    return sorted(set(["sbatch", "squeue", "sacct", "srun", "flock", "sha256sum", "python3", *names]))


def environment_plan(config, name, explicit=(), requested_modules=()):
    item = definition(config, name) if name else {}
    modules = item.get("modules", []) if name else requested_modules
    if name and requested_modules and requested_modules != modules:
        raise RequestError("INVALID_ARGUMENTS", "Do not override configured software modules")
    if any(not isinstance(x, str) or not re.fullmatch(r"[A-Za-z0-9_+-]+(?:/[A-Za-z0-9_.+-]+)*", x) or ".." in x.split("/") for x in modules):
        raise RequestError("INVALID_ARGUMENTS", "Use approved module names, not paths or shell commands")
    return executables(config, name, explicit), list(modules)


def _render_abaqus(item, values, tokens, modules):
    executable = absolute_executable(item.get("executable"))
    cpus = tokens["cpus"]
    input_relative = tokens["input_relative"]
    stem = posixpath.splitext(posixpath.basename(input_relative))[0]
    job = stem if re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", stem) else tokens["job_name"]
    partition = item.get("partition")
    license_file = item.get("license_file")
    mpi = item.get("mpi_implementation", "IMPI")
    double = item.get("double", "off")
    lines = ["#!/bin/bash", "#SBATCH --job-name=Abaqus-" + job,
             "#SBATCH --output=std.out", "#SBATCH --error=std.err",
             *([f"#SBATCH --partition={partition}"] if partition else []),
             "#SBATCH --nodes=" + str(values["nodes"]),
             "#SBATCH --ntasks=" + str(values["ntasks"]),
             "#SBATCH --cpus-per-task=" + str(values["cpus_per_task"]),
             "#SBATCH --mem=" + values["memory"], "#SBATCH --time=" + values["time"],
             '#SBATCH --export=ALL,EhpcOutputFile="",localRun="False"',
             "set -m", "set -eo pipefail",
             "unset SLURM_MEM_PER_CPU", "unset SLURM_MEM_PER_GPU", "unset SLURM_MEM_PER_NODE",
             'cd "${SLURM_SUBMIT_DIR}"']
    if modules:
        lines.append("module load " + " ".join(shlex.quote(x) for x in modules))
    lines += ["export LD_LIBRARY_PATH=/usr/lib64/:${LD_LIBRARY_PATH:-}",
              "export DSY_Force_OS=linux_a64"]
    if item.get("nolicensecheck") is True:
        lines.append("export NOLICENSECHECK=true")
    if license_file:
        lines.append("export LM_LICENSE_FILE=" + shlex.quote(license_file))
    lines.append("export PATH=" + shlex.quote(posixpath.dirname(executable)) + ':"$PATH"')
    lines += ["ulimit -s unlimited", "ulimit -l unlimited",
              'mkdir -p "$PWD/tmp"',
              'SLURM_HOSTS_FILE="slurm-hosts-${SLURM_JOB_ID}.out"',
              'srun hostname > "$SLURM_HOSTS_FILE"',
              'mp_host_list="["',
              'separator=""',
              'for HOST in $(sort "$SLURM_HOSTS_FILE" | uniq); do',
              '    count=$(grep -c "^${HOST}$" "$SLURM_HOSTS_FILE")',
              "    mp_host_list=\"${mp_host_list}${separator}['${HOST}',${count}]\"",
              '    separator=","',
              'done',
              'mp_host_list="${mp_host_list}]"',
              'rm -f "$SLURM_HOSTS_FILE"',
              "cat > abaqus_v6.env <<'EOF'"]
    if license_file:
        lines += ["license_server_type=FLEXNET", 'abaquslm_license_file="' + license_file + '"']
    lines += ["max_history_requests=0", "standard_parallel=ALL", "ask_delete=OFF",
              "mp_mpi_implementation=" + mpi, "import os", "os.environ['I_MPI_FABRICS']='shm:tcp'", "EOF",
              'printf "mp_host_list=%s\\n" "$mp_host_list" >> abaqus_v6.env',
              "exec " + shlex.quote(executable)
              + " input=" + shlex.quote(input_relative)
              + " cpus=" + str(cpus) + " mp_mode=MPI job=" + shlex.quote(job)
              + " double=" + double + ' scratch="$PWD/tmp" int']
    return "\n".join(lines) + "\n", values


def render(config, name, files, resources, parameters, job_name):
    item = definition(config, name)
    if item.get("foreground") is not True:
        raise RequestError("NEEDS_SOFTWARE_CONFIGURATION", "Confirm the configured launcher waits for the actual solver process; set foreground=true")
    values = {
        "nodes": 1,
        "ntasks": 1,
        "cpus_per_task": 1,
        "memory": item.get("default_memory") or "1G",
        "time": item.get("default_time") or "01:00:00",
        **resources,
    }
    if set(values) - {"nodes", "ntasks", "cpus_per_task", "memory", "time"}:
        raise RequestError("INVALID_ARGUMENTS", "Unknown resource field")
    for key in ("nodes", "ntasks", "cpus_per_task"):
        if type(values[key]) is not int or values[key] < 1:
            raise RequestError("INVALID_ARGUMENTS", "Resource counts must be positive integers")
    if not files and item.get("input_required", True):
        raise RequestError("INVALID_ARGUMENTS", "This software profile requires a computation input")
    if values["nodes"] > 1 and item.get("supports_multinode") is not True:
        raise RequestError("INVALID_CONFIGURATION", "Configure and validate this solver's multi-node/MPI mapping before using multiple nodes")
    if type(values["memory"]) is not str or type(values["time"]) is not str or not re.fullmatch(r"[1-9][0-9]*[KMGTP]", values["memory"]) or not re.fullmatch(r"(?:[0-9]+-)?[0-9]+:[0-5][0-9]:[0-5][0-9]", values["time"]):
        raise RequestError("INVALID_ARGUMENTS", "Invalid memory/time resource format")
    allowed = item.get("parameters", {})
    if set(parameters) - set(allowed) or any(k.lower() in {"password", "secret", "token", "private_key"} for k in parameters):
        raise RequestError("INVALID_ARGUMENTS", "Unknown or credential-like software parameters")
    for key, value in parameters.items():
        expected = allowed[key]
        if (expected == "integer" and type(value) is not int) or (expected == "string" and type(value) is not str) or expected not in {"integer", "string"}:
            raise RequestError("INVALID_ARGUMENTS", "Invalid software parameter type")
    tokens = {**parameters, "job_name": job_name, "cpus": values["ntasks"] * values["cpus_per_task"],
              "ntasks": values["ntasks"], "input_name": files[0].name if files else "",
              "input_relative": files[0].as_posix() if files else ""}
    executable = absolute_executable(item.get("executable"))
    modules = item.get("modules", [])
    if any(not isinstance(x, str) or not re.fullmatch(r"[A-Za-z0-9_./+-]+", x) for x in modules):
        raise RequestError("INVALID_CONFIGURATION", "Module names cannot be shell commands")
    if item.get("template") == "abaqus":
        return _render_abaqus(item, values, tokens, modules)
    argv = [executable, *item.get("arguments", [])]
    if any(not isinstance(arg, str) for arg in argv):
        raise RequestError("INVALID_CONFIGURATION", "Configure an executable and argument list")
    try:
        argv = [arg.format_map(tokens) for arg in argv]
    except (KeyError, ValueError) as exc:
        raise RequestError("INVALID_CONFIGURATION", "Unknown/missing software command placeholder") from exc
    if any(any(c in arg for c in "\r\n\x00") for arg in argv):
        raise RequestError("INVALID_ARGUMENTS", "Command arguments must be single-line values")
    lines = ["#!/bin/bash", "#SBATCH --job-name=" + job_name, "#SBATCH --output=stdout.log", "#SBATCH --error=stderr.log",
             *(f"#SBATCH --{key.replace('_', '-')}={values[key]}" for key in ("nodes", "ntasks", "cpus_per_task")),
             "#SBATCH --mem=" + values["memory"], "#SBATCH --time=" + values["time"], "set -euo pipefail"]
    if modules:
        lines.append("module load " + " ".join(shlex.quote(x) for x in modules))
    directories = path_directories([executable])
    if directories:
        lines.append("export PATH=" + ":".join(shlex.quote(d) for d in directories) + ':"$PATH"')
    lines.append("exec " + " ".join(shlex.quote(arg) for arg in argv))
    return "\n".join(lines) + "\n", values
