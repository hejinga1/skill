"""Export the canonical skill for an explicit Hermes invocation."""
import argparse
import os
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--home", default=os.environ.get("HERMES_HOME"))
    args = parser.parse_args()
    if not args.home:
        parser.error("Provide --home or HERMES_HOME")
    root = Path(__file__).resolve().parents[2]
    home = Path(args.home).resolve(strict=True)
    skills = home / "skills"
    if not skills.is_dir():
        raise ValueError("Hermes skills directory is missing")
    destination = skills / "cae/geom-clean/SKILL.md"
    source = root / "integrations/hermes/skill/SKILL.md"
    if not source.is_file():
        raise FileNotFoundError(source)
    if source.is_relative_to(skills.resolve()):
        print(f"Formal Hermes skill already available: {source}")
        print("Load as geom-clean")
        return
    if destination.exists():
        raise FileExistsError("An installed geom-clean skill already exists; preserve and review it before updating")
    text = source.read_text(encoding="utf-8")
    python = (root / ".venv/Scripts/python.exe").as_posix()
    text += f'''

## 本机 Hermes 执行入口

项目根目录：`{root.as_posix()}`。
独立 Python：`{python}`。
用户只要求“整理分类”时使用：

```text
"{python}" -m geom_clean.runner --classify-only --input "<用户指定的STEP/HM路径>"
```

完整几何清理使用相同命令并省略 `--classify-only`。
通过terminal工具实际执行命令，等待完成后按真实回执报告。分类模式只验收组件、Assembly、对象数/引用及HM重载，几何有效性状态为not_checked。
'''
    destination.parent.mkdir(parents=True, exist_ok=False)
    destination.write_text(text, encoding="utf-8")
    print(f"Installed Hermes skill: {destination}")
    print("Load as geom-clean")


if __name__ == "__main__":
    main()
