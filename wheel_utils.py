"""The wheel bookkeeping `tox -e sync-composapy` does in the product tree: the wheel in DataLabService's static/wheels, its
item in the .csproj, the requirements files, and the shared DataLab environments."""

import re
import shutil
import stat
import subprocess
import xml.etree.ElementTree as et
from dataclasses import dataclass, field
from pathlib import Path, WindowsPath

from wheel_filename import ParsedWheelFilename, parse_wheel_filename

from _const import (
    DATALABSERVICE_CSPROJ,
    XML_NAMESPACE,
    DATALABSERVICE_STATIC_DIR,
    DATALABSERVICE_WHEELS_DIR,
    _DEV_REQUIREMENTS_TXT,
    dev_python_exe,
)

et.register_namespace("", XML_NAMESPACE)


def remove_old_composapy_wheels() -> None:
    """Deletes every composapy wheel in static\\wheels and its item in the .csproj. The new wheel is added afterwards."""
    for wheel in DATALABSERVICE_WHEELS_DIR.glob("composapy-*.whl"):
        _delete(wheel)
    remove_composapy_csproj_items()


def _delete(path: Path) -> None:
    try:
        path.unlink()
    except (
        PermissionError
    ):  # a read-only file, such as one copied from an older checkout
        path.chmod(stat.S_IWRITE)
        path.unlink()


def remove_composapy_csproj_items() -> None:
    tree = et.parse(DATALABSERVICE_CSPROJ)
    root = tree.getroot()

    prefix = "static\\wheels\\composapy-"
    for item_group in root.iter(f"{{{XML_NAMESPACE}}}ItemGroup"):
        for item in list(item_group):  # copy, since we remove while looping
            include = item.get("Include", "").replace("/", "\\").lower()
            if item.tag == f"{{{XML_NAMESPACE}}}None" and include.startswith(prefix):
                item_group.remove(item)

    tree.write(DATALABSERVICE_CSPROJ)


@dataclass
class LocalWheel:
    """Handles operations related to adding a freshly built wheel to the product tree and to the local DataLab
    environments."""

    path: Path
    wheel_info: ParsedWheelFilename = field(init=False)

    def __post_init__(self):
        self.wheel_info = parse_wheel_filename(self.path)

    def add(self, python_versions) -> None:
        self._add_to_static_wheels_dir()
        self._add_to_csproj()
        for py_v in python_versions:
            self._update_requirements_dot_txt(py_v)
            self._inline_update_python_venv(py_v)

    def _add_to_csproj(self) -> None:
        tree = et.parse(DATALABSERVICE_CSPROJ)
        root = tree.getroot()

        # this selects the ItemGroup element with sub-element None that has attribute Include
        item_group = root.find(
            f".//{{{XML_NAMESPACE}}}ItemGroup/{{{XML_NAMESPACE}}}None[@Include]/.."
        )

        # add a new None element with an Include attribute equal to the relative wheel_info path
        relative_wheel_path = str(WindowsPath(f"static/wheels/{self.wheel_info}"))
        wheel_element = item_group.find(
            f".//{{{XML_NAMESPACE}}}None[@Include='{relative_wheel_path}']"
        )
        # return if element already exists, no need to add it again. be sure to check for None,
        # __bool__() checks the length of contained nodes to discern true/false
        if wheel_element is not None:
            return

        new_wheel_element = et.Element(f"{{{XML_NAMESPACE}}}None")
        new_wheel_element.set("Include", relative_wheel_path)

        # add the None element to the appropriate ItemGroup element
        item_group.append(new_wheel_element)

        # pretty print formatting for xml
        _indent(root)

        # update the csproj with changes
        tree.write(DATALABSERVICE_CSPROJ)

    def _add_to_static_wheels_dir(self) -> None:
        shutil.copy(self.path, DATALABSERVICE_WHEELS_DIR)

    def _update_requirements_dot_txt(self, python_version) -> None:
        req_dot_txt = DATALABSERVICE_STATIC_DIR.joinpath(
            _DEV_REQUIREMENTS_TXT[python_version]
        )

        # package names use dash instead of underscore for requirements.txt
        project_name = self.wheel_info.project.replace("_", "-")

        with open(req_dot_txt, "r") as _file:
            lines = _file.readlines()

        updated_lines = False
        for n, line in enumerate(lines):
            result = re.match(r"(" + project_name + r")(==)?", line)
            if result:
                lines[n] = f"{project_name}\n"
                updated_lines = True
                break  # leave loop once line is updated

        if not updated_lines:
            lines.append(f"{project_name}\n")

        with open(req_dot_txt, "w") as _file:
            _file.writelines(lines)

    def _inline_update_python_venv(self, python_version) -> None:
        run = subprocess.run(
            [
                f"{dev_python_exe(python_version)}",
                "-m",
                "pip",
                "install",
                f"{self.wheel_info.project}=={self.wheel_info.version}",
                "--no-index",
                "--no-deps",
                "--force-reinstall",
                f"--find-links",
                f"{DATALABSERVICE_WHEELS_DIR.as_posix()}",
            ]
        )
        if run.returncode != 0:
            print(
                f"Failed to update {self.wheel_info.project} package inline. You will need to "
                f"restart the datalabservice to have this change deployed to your python "
                f"environment."
            )


def _indent(elem, level=0) -> None:
    """https://stackoverflow.com/questions/3095434/inserting-newlines-in-xml-file-generated-via-xml-etree-elementtree-in-python"""
    i = "\n" + level * "  "
    if len(elem):
        if not elem.text or not elem.text.strip():
            elem.text = i + "  "
        if not elem.tail or not elem.tail.strip():
            elem.tail = i
        for elem in elem:
            _indent(elem, level + 1)
        if not elem.tail or not elem.tail.strip():
            elem.tail = i
    else:
        if level and (not elem.tail or not elem.tail.strip()):
            elem.tail = i
