"""The wheel bookkeeping `tox -e sync-composapy` does in the product tree, run against a scratch copy of it."""

import stat
import xml.etree.ElementTree as et
from types import SimpleNamespace

import pytest

import _const
import wheel_utils
from wheel_utils import LocalWheel, remove_old_composapy_wheels

NAMESPACE = "http://schemas.microsoft.com/developer/msbuild/2003"
CSPROJ = f"""<?xml version="1.0" encoding="utf-8"?>
<Project xmlns="{NAMESPACE}">
  <ItemGroup>
    <None Include="static\\requirements311.txt" />
    <None Include="static\\wheels\\composapy-0.9.0-py3-none-any.whl" />
    <None Include="static\\wheels\\other-1.0-py3-none-any.whl" />
  </ItemGroup>
</Project>
"""


@pytest.fixture
def product(tmp_path, monkeypatch):
    static = tmp_path / "static"
    wheels = static / "wheels"
    wheels.mkdir(parents=True)
    csproj = tmp_path / "CompAnalytics.DataLabService.csproj"
    csproj.write_text(CSPROJ, encoding="utf-8")
    (static / "requirements311.txt").write_text(
        "composapy==0.9.0\nnumpy\n", encoding="utf-8"
    )
    (wheels / "composapy-0.9.0-py3-none-any.whl").write_bytes(b"old")
    (wheels / "other-1.0-py3-none-any.whl").write_bytes(b"other")
    monkeypatch.setattr(wheel_utils, "DATALABSERVICE_STATIC_DIR", static)
    monkeypatch.setattr(wheel_utils, "DATALABSERVICE_WHEELS_DIR", wheels)
    monkeypatch.setattr(wheel_utils, "DATALABSERVICE_CSPROJ", csproj)
    monkeypatch.setattr(
        wheel_utils, "_DEV_REQUIREMENTS_TXT", {"py311": "requirements311.txt"}
    )
    return SimpleNamespace(static=static, wheels=wheels, csproj=csproj)


def csproj_includes(csproj):
    root = et.parse(csproj).getroot()
    return [item.get("Include") for item in root.iter(f"{{{NAMESPACE}}}None")]


def test_old_composapy_wheels_and_their_csproj_items_are_removed(product):
    remove_old_composapy_wheels()
    assert not list(product.wheels.glob("composapy-*.whl"))
    assert (product.wheels / "other-1.0-py3-none-any.whl").exists()
    assert csproj_includes(product.csproj) == [
        "static\\requirements311.txt",
        "static\\wheels\\other-1.0-py3-none-any.whl",
    ]


def test_a_read_only_old_wheel_is_still_removed(product):
    old = product.wheels / "composapy-0.9.0-py3-none-any.whl"
    old.chmod(stat.S_IREAD)
    remove_old_composapy_wheels()
    assert not old.exists()


def test_removing_with_no_old_wheels_changes_nothing_else(product):
    (product.wheels / "composapy-0.9.0-py3-none-any.whl").unlink()
    remove_old_composapy_wheels()
    assert (product.wheels / "other-1.0-py3-none-any.whl").exists()


def test_adding_a_wheel_copies_it_and_adds_one_csproj_item(product, tmp_path):
    new = tmp_path / "composapy-1.0.0-py3-none-any.whl"
    new.write_bytes(b"new")
    remove_old_composapy_wheels()
    LocalWheel(path=new).add([])
    assert (product.wheels / new.name).read_bytes() == b"new"
    assert csproj_includes(product.csproj).count(f"static\\wheels\\{new.name}") == 1


def test_adding_the_same_wheel_twice_does_not_repeat_its_csproj_item(product, tmp_path):
    new = tmp_path / "composapy-1.0.0-py3-none-any.whl"
    new.write_bytes(b"new")
    LocalWheel(path=new).add([])
    LocalWheel(path=new).add([])
    assert csproj_includes(product.csproj).count(f"static\\wheels\\{new.name}") == 1


def test_the_requirements_line_loses_its_pin(product, tmp_path):
    new = tmp_path / "composapy-1.0.0-py3-none-any.whl"
    new.write_bytes(b"new")
    LocalWheel(path=new)._update_requirements_dot_txt("py311")
    assert (product.static / "requirements311.txt").read_text(
        encoding="utf-8"
    ) == "composapy\nnumpy\n"


def test_a_requirements_file_without_composapy_gets_a_line(product, tmp_path):
    (product.static / "requirements311.txt").write_text("numpy\n", encoding="utf-8")
    new = tmp_path / "composapy-1.0.0-py3-none-any.whl"
    new.write_bytes(b"new")
    LocalWheel(path=new)._update_requirements_dot_txt("py311")
    assert (product.static / "requirements311.txt").read_text(
        encoding="utf-8"
    ) == "numpy\ncomposapy\n"


def test_nothing_needs_the_tfs_client_any_more():
    assert not hasattr(_const, "TF_EXE_PATH")
    assert not hasattr(wheel_utils, "tfs_command")
