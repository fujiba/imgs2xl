"""imgs2xl のテスト。

画像処理は Pillow、Excel 出力は openpyxl に任せているので、
依存の更新でここが壊れていないかを確かめるのが主な目的。
"""

import os

import openpyxl
import pytest
from PIL import Image

import imgs2xl
from imgs2xl.metadata import get_file_metadata, get_image_metadata

XMP = (
    b'<x:xmpmeta xmlns:x="adobe:ns:meta/">'
    b'<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
    b'<rdf:Description xmlns:xmp="http://ns.adobe.com/xap/1.0/" xmp:Rating="5"/>'
    b"</rdf:RDF></x:xmpmeta>"
)


def _make_jpeg(path, size=(800, 600), color=(30, 90, 200)):
    img = Image.new("RGB", size, color)
    exif = Image.Exif()
    exif[0x010F] = "FUJIBA"  # Make
    exif[0x0110] = "TestCam"  # Model
    img.save(path, "JPEG", exif=exif, xmp=XMP)


@pytest.fixture
def images(tmp_path):
    src = tmp_path / "src"
    src.mkdir()
    _make_jpeg(src / "a.jpg")
    _make_jpeg(src / "b.jpg", size=(300, 900))
    Image.new("RGBA", (200, 200), (255, 0, 0, 128)).save(src / "c.png")
    (src / "note.txt").write_text("画像ではないファイル", encoding="utf-8")
    sub = src / "sub"
    sub.mkdir()
    _make_jpeg(sub / "d.jpg")
    return src


def test_image_metadata_reads_exif_and_xmp(images):
    path = str(images / "a.jpg")
    metadata = {}
    get_file_metadata(path, metadata)
    with Image.open(path) as img:
        get_image_metadata(img, metadata)

    assert metadata["File:FileName"] == "a.jpg"
    assert metadata["File:MIMEType"] == "image/jpeg"
    assert metadata["File:ImageWidth"] == 800
    assert metadata["File:ImageHeight"] == 600
    assert metadata["EXIF:Make"] == "FUJIBA"
    assert metadata["EXIF:Model"] == "TestCam"
    assert metadata["XMP:Rating"] == "5"


def test_run_writes_thumbnails_and_tags(images, tmp_path):
    out = tmp_path / "out.xlsx"
    imgs2xl.run(str(images), str(out), 160, ["EXIF:Make", "EXIF:Model"], False)

    assert out.exists()
    ws = openpyxl.load_workbook(out).worksheets[0]
    assert ws.title == "image list"
    assert [c.value for c in ws[1]] == ["No.", "Thumbnail", "Filename", "EXIF:Make", "EXIF:Model"]

    # 再帰しないので sub/d.jpg は入らない。テキストファイルは飛ばされる
    filenames = [ws.cell(row=r, column=3).value for r in range(2, ws.max_row + 1)]
    assert filenames == ["a.jpg", "b.jpg", "c.png"]
    assert ws.cell(row=2, column=4).value == "FUJIBA"
    assert ws.cell(row=2, column=5).value == "TestCam"
    assert not ws.cell(row=4, column=4).value  # PNG には EXIF がない

    assert len(ws._images) == 3


def test_thumbnails_fit_in_requested_size(images, tmp_path):
    out = tmp_path / "out.xlsx"
    imgs2xl.run(str(images), str(out), 160, [], False)

    ws = openpyxl.load_workbook(out).worksheets[0]
    for image in ws._images:
        with Image.open(image.ref) as thumb:
            assert max(thumb.size) <= 160


def test_run_recursive_and_fullpath(images, tmp_path):
    out = tmp_path / "out.xlsx"
    imgs2xl.run(str(images), str(out), 120, [], True, fullpath=True)

    ws = openpyxl.load_workbook(out).worksheets[0]
    filenames = [ws.cell(row=r, column=3).value for r in range(2, ws.max_row + 1)]
    assert len(filenames) == 4
    assert all(os.path.isabs(f) for f in filenames)
    assert any(f.endswith(os.path.join("sub", "d.jpg")) for f in filenames)


def test_callback_is_called_for_each_file(images, tmp_path):
    calls = []
    imgs2xl.run(
        str(images),
        str(tmp_path / "out.xlsx"),
        120,
        [],
        False,
        callback=lambda f, total, n: calls.append((os.path.basename(f), total, n)),
    )
    assert [c[2] for c in calls] == list(range(1, len(calls) + 1))
    assert {c[0] for c in calls} >= {"a.jpg", "b.jpg", "c.png", "note.txt"}


def test_json_roundtrip(tmp_path):
    path = tmp_path / "params.json"
    imgs2xl.output_json(str(path), "~/photos", "out.xlsx", True, 240, ["EXIF:Model"], True)
    assert imgs2xl.input_json(str(path)) == {
        "inputdir": "~/photos",
        "output": "out.xlsx",
        "recursive": True,
        "size": 240,
        "tags": ["EXIF:Model"],
        "fullpath": True,
    }
