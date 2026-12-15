import numpy as np
import pytest
from PIL import Image

from film_processor.cli import main


def test_list_shows_stocks(capsys):
    assert main(["list"]) == 0
    out = capsys.readouterr().out
    assert "bw-400" in out and "color-400" in out and "rodinal-1+25" in out


def test_chart_process_and_microscope(tmp_path, capsys):
    chart = tmp_path / "chart.png"
    assert main(["chart", "-o", str(chart), "--width", "400"]) == 0
    assert main(["process", str(chart), "-o", str(tmp_path), "--stock", "bw-400",
                 "--keep-film", "--seed", "2"]) == 0
    for name in ("chart_negative.jpg", "chart_print.jpg", "chart.latent.npz", "chart.neg.npz"):
        assert (tmp_path / name).exists()
    with Image.open(tmp_path / "chart_print.jpg") as img:
        assert img.size[0] == 400

    micro = tmp_path / "micro.png"
    assert main(["microscope", str(tmp_path / "chart.neg.npz"), "-o", str(micro),
                 "--pixels", "120", "--size", "20"]) == 0
    with Image.open(micro) as img:
        assert np.asarray(img).shape == (120, 120, 3)


def test_errors_are_reported_without_a_traceback(tmp_path, capsys):
    chart = tmp_path / "chart.png"
    main(["chart", "-o", str(chart), "--width", "200"])
    assert main(["process", str(chart), "-o", str(tmp_path), "--stock", "color-400",
                 "--developer", "d76"]) == 1
    assert "filmproc: error:" in capsys.readouterr().err
    assert main(["print", str(chart), "-o", str(tmp_path / "x.jpg")]) == 1
    # Unknown choices are caught by the argument parser, which exits with status 2.
    with pytest.raises(SystemExit) as exc:
        main(["process", str(chart), "--stock", "no-such-film"])
    assert exc.value.code == 2
