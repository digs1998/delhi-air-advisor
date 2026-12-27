import json

from air_advisor import changed


def data(*readings, generated="a"):
    return {"generated_at": generated,
            "stations": [{"id": i, "latest": {"time": t, "pm25": v}} for i, t, v in readings]}


def test_same_readings_are_not_republished_even_if_exported_later():
    assert not changed.changed(data((1, "t1", 80), generated="b"), data((1, "t1", 80)))


def test_new_reading_or_station_is_published():
    old = data((1, "t1", 80))
    assert changed.changed(data((1, "t2", 80)), old)
    assert changed.changed(data((1, "t1", 80), (2, "t1", 5)), old)
    assert changed.changed(old, None)


def test_publishes_when_nothing_can_be_read_from_the_site(tmp_path, capsys):
    new = tmp_path / "air.json"
    new.write_text(json.dumps(data((1, "t1", 80))))
    changed.main(str(new), (tmp_path / "missing.json").as_uri())
    changed.main(str(new), new.as_uri())
    assert capsys.readouterr().out.split() == ["true", "false"]
