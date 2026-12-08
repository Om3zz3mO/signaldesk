import pytest

from signaldesk.dbguard import check_local_url


def test_accepts_a_local_test_database():
    url = "postgresql://postgres:pw@localhost:5434/signaldesk_test"
    assert check_local_url(url, "test") == url


def test_rejects_remote_hosts_such_as_neon():
    with pytest.raises(ValueError, match="localhost"):
        check_local_url("postgresql://u:p@ep-x.aws.neon.tech/signaldesk_test", "test")


def test_a_look_alike_hostname_is_rejected():
    with pytest.raises(ValueError, match="localhost"):
        check_local_url("postgresql://u:p@localhost.evil.example/signaldesk_test", "test")


def test_rejects_other_database_names():
    with pytest.raises(ValueError, match="test"):
        check_local_url("postgresql://u:p@localhost/neondb", "test")
    with pytest.raises(ValueError):
        check_local_url("postgresql://u:p@localhost", "test")