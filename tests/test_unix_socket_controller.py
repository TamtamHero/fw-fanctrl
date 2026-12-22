import socket
import threading
import time

import pytest

import fw_fanctrl.socketController.UnixSocketController as unix_socket_module
from fw_fanctrl.dto.command_result.CommandResult import CommandResult
from fw_fanctrl.enum.CommandStatus import CommandStatus
from fw_fanctrl.socketController.UnixSocketController import UnixSocketController


def wait_for_socket(path, timeout=5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if path.exists():
            return
        time.sleep(0.01)
    pytest.fail("server socket did not appear")


def test_server_survives_client_disconnect_mid_reply(tmp_path, monkeypatch):
    socket_path = tmp_path / "commands.sock"
    monkeypatch.setattr(unix_socket_module, "SOCKETS_FOLDER_PATH", str(tmp_path))
    monkeypatch.setattr(unix_socket_module, "COMMANDS_SOCKET_FILE_PATH", str(socket_path))

    in_callback = threading.Event()
    replied = threading.Event()
    calls = []

    def callback(args):
        calls.append(args)
        if len(calls) == 1:
            in_callback.set()
            replied.wait(5)
        return CommandResult(CommandStatus.SUCCESS)

    controller = UnixSocketController()
    server = threading.Thread(
        target=controller.start_server_socket,
        kwargs={"command_callback": callback},
        daemon=True,
    )
    server.start()
    wait_for_socket(socket_path)

    client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    client.connect(str(socket_path))
    client.sendall(b"print active")
    assert in_callback.wait(5)
    # The client disappears before the server sends its reply.
    client.close()
    time.sleep(0.05)
    replied.set()

    server.join(timeout=5)
    assert server.is_alive(), "socket server thread died after client disconnect"
    assert controller.is_server_socket_running()

    # A later request must still be served.
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as second:
        second.settimeout(5)
        second.connect(str(socket_path))
        second.sendall(b"print active")
        response = second.recv(4096)
    assert response.decode() == "Success!"
    assert len(calls) == 2
    controller.stop_server_socket()
