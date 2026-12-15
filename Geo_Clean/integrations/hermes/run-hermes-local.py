"""Invoke Hermes with a process-local terminal override for desktop CAD tasks."""
import argparse
import os
import shlex
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--home", required=True)
    parser.add_argument("--input", required=True)
    parser.add_argument("--output-dir")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2]
    source = Path(args.input).resolve(strict=True)
    os.environ["HERMES_HOME"] = str(Path(args.home).resolve(strict=True))
    settings = {"TERMINAL_ENV": "local", "TERMINAL_CWD": str(root),
                "TERMINAL_TIMEOUT": "900", "TERMINAL_MAX_FOREGROUND_TIMEOUT": "900"}
    # Hermes deliberately reloads profile .env files. Reapply only this
    # invocation's terminal settings after those loads; no profile file is edited.
    import hermes_cli.env_loader as loader
    original = loader.load_hermes_dotenv
    def load_for_local(*a, **kw):
        result = original(*a, **kw)
        os.environ.update(settings)
        return result
    loader.load_hermes_dotenv = load_for_local
    import cli
    cli.CLI_CONFIG.setdefault("terminal", {}).update(backend="local", env_type="local", cwd=str(root), timeout=900)
    cli.CLI_CONFIG.setdefault("display", {}).update(show_reasoning=False, reasoning_full=False)
    os.environ.update(settings)
    command_parts = [shlex.quote((root / ".venv/Scripts/python.exe").as_posix()),
        "-m", "geom_clean.runner", "--classify-only", "--input", shlex.quote(source.as_posix())]
    if args.output_dir:
        command_parts.extend(["--output-dir", shlex.quote(Path(args.output_dir).resolve().as_posix())])
    command = " ".join(command_parts)
    prompt = f'''请使用已加载的geom-clean正式版skill对用户指定文件执行真实整理分类。
输入文件：{source.as_posix()}
用户已确认的输出根目录：{args.output_dir or "默认源目录"}；在其中创建唯一任务目录，源文件保持原始输入。
本次会话终端已在进程内设置为Windows本地Git Bash，可访问本机D盘。先调用skill_view(name="geom-clean")确认技能。
通过terminal执行以下现成命令一次，timeout=900，等待实际终态：
{command}
本次任务是模型导入、Assembly核对、组件整理、保存和重载分类验收。使用现有执行器处理模型，不修改技能、配置或代码，不重复提交已启动任务。
只依据实际回执报告成功或失败、整理前后组件/Assembly数量、归并组数、输出HM完整路径、源文件保护及当前Hermes session_id。
本次分类模式的几何有效性状态为not_checked。若执行失败，报告实际失败阶段和原生错误。'''
    cli.main(query=prompt, skills=["geom-clean"], toolsets="terminal,skills", max_turns=12,
             quiet=True, pass_session_id=True)


if __name__ == "__main__":
    main()
