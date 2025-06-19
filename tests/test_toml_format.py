import pytest
import tomli


def test_toml_format():
    with open("aluda_system_model.toml", "rb") as input:
        data = tomli.load(input)
        assert isinstance(data, dict), "The file should be a dictionary"
