"""Clients on a network: each sends and is sent one JSON message per line.

The table is only ever touched by the thread in Server.run. Each connection has two more, which pass lines to and from it, so a
client that is slow or silent holds nobody up. There is no encryption, so by default only this computer can connect.
"""
import queue
import socket
import threading

from .messages import Rejected, encode

PORT = 8080  # of every server, the web pages included
LONGEST = 64 * 1024  # bytes in a line from a client, which has little to say
BACKLOG = 5000  # messages that a client may leave unread before it is cut off


class Connection:
    """One client. What it sends goes to `inbox` as (connection, line), and as (connection, None) once it has gone."""

    def __init__(self, connected, inbox):
        self.socket, self.inbox = connected, inbox
        self.outbox = queue.Queue(BACKLOG)
        self.writer = threading.Thread(target=self._write, daemon=True)
        self.writer.start()
        threading.Thread(target=self._read, daemon=True).start()

    def send(self, line):
        try:
            self.outbox.put_nowait(line)
        except queue.Full:
            self._hang_up()

    def close(self):
        """Closes it once it has been sent everything."""
        try:
            self.outbox.put_nowait(None)
        except queue.Full:
            self._hang_up()

    def _hang_up(self):
        try:
            self.socket.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass  # it has gone already

    def _write(self):
        try:
            while (line := self.outbox.get()) is not None:
                self.socket.sendall(line.encode() + b"\n")
        except OSError:
            pass
        self._hang_up()

    def _read(self):
        try:
            with self.socket, self.socket.makefile("rb") as lines:
                while line := lines.readline(LONGEST + 1):
                    if len(line) > LONGEST:
                        self.send(encode(Rejected("That line is too long.")))
                        self.close()
                        self.writer.join(5)
                        break
                    if line.endswith(b"\n"):
                        self.inbox.put((self, line.decode("utf-8", "replace")))
        except OSError:
            pass
        self.inbox.put((self, None))


def listen(host, port):
    """A socket that listens there, which fails if any other does. Windows would let one on 127.0.0.1 share its port with one on 0.0.0.0."""
    if not hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
        return socket.create_server((host, port))
    listening = socket.socket()
    try:
        listening.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        listening.bind((host, port))
        listening.listen()
    except OSError:
        listening.close()
        raise
    return listening


class Server:
    def __init__(self, table, host="127.0.0.1", port=PORT):
        self.table = table
        self.inbox = queue.Queue(BACKLOG)
        self.socket = listen(host, port)
        self.port = self.socket.getsockname()[1]
        self.connections = set()

    def run(self):
        """Plays the game until it is over and everyone has left, or until close is called."""
        threading.Thread(target=self._accept, daemon=True).start()
        while not self.table.over or self.table.sitting:
            busy = self.table.step()  # a bot's choice, between messages
            try:
                connection, line = self.inbox.get(timeout=0 if busy else 1)  # Windows can't interrupt a wait without an end
            except queue.Empty:
                continue
            if connection is None:
                break
            if line is not None:
                self.table.receive(connection, line)
                continue
            self.table.leave(connection)
            self.connections.discard(connection)
        self.socket.close()
        for connection in list(self.connections):
            connection.close()

    def close(self):
        """Makes `run` stop, from another thread."""
        self.inbox.put((None, None))

    def _accept(self):
        while True:
            try:
                connected, _ = self.socket.accept()
            except OSError:
                return  # closed
            self.connections.add(Connection(connected, self.inbox))
