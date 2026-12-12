import pytest
import tempfile
import os
import shutil

from run import create_app


@pytest.fixture
def app():
    """Creates a fresh app instance backed by temporary database files.

    One temp file per database so each module's connections stay isolated.
    Both are deleted automatically in teardown.
    """

    inv_fd, inv_path = tempfile.mkstemp(suffix=".db")
    mem_fd, mem_path = tempfile.mkstemp(suffix=".db")
    plt_fd, plt_path = tempfile.mkstemp(suffix=".db")
    os.close(inv_fd)
    os.close(mem_fd)
    os.close(plt_fd)
    upload_dir = tempfile.mkdtemp()

    class TestConfig:
        TESTING = True
        SECRET_KEY = "test-secret-key"
        INVESTMENT_DATABASE = inv_path
        MEMBERSHIPS_DATABASE = mem_path
        PLANTS_DATABASE = plt_path
        PLANTS_UPLOAD_FOLDER = upload_dir

    app = create_app(TestConfig)

    yield app

    os.unlink(inv_path)
    os.unlink(mem_path)
    os.unlink(plt_path)
    shutil.rmtree(upload_dir, ignore_errors=True)


@pytest.fixture
def client(app):
    """A test client for making HTTP requests against the app."""
    return app.test_client()