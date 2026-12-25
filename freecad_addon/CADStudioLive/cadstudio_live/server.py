"""The loopback socket of the live view: one client at a time, one line of JSON per message (F57, C23).

Qt delivers the signals on FreeCAD's window thread, so the session draws there without extra dispatching.
"""

from PySide6 import QtCore, QtNetwork

from .session import MAX_LINE_BYTES, Connection, encode, failure

HELLO_MS = 5000  # a client that has not said hello by then is dropped
LINGER_MS = 300
IDLE_MS = 30000  # and so is one that says nothing for this long while no step is drawn


class LiveServer(QtCore.QObject):
    def __init__(self, session, hello_ms=HELLO_MS, idle_ms=IDLE_MS):
        super().__init__()
        self.session = session
        self.idle_ms = idle_ms
        self.hello_ms = hello_ms
        self.socket = None
        self.connection = None
        self.buffer = b""
        self.waiting = 0  # messages without an answer yet
        self.timer = QtCore.QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self._idle)
        self.server = QtNetwork.QTcpServer(self)
        self.server.newConnection.connect(self._accept)

    def listen(self):
        """Listen on 127.0.0.1, any free port. Returns the port."""
        loopback = QtNetwork.QHostAddress(
            QtNetwork.QHostAddress.SpecialAddress.LocalHost
        )
        if not self.server.listen(loopback, 0):
            raise RuntimeError(self.server.errorString())
        return self.server.serverPort()

    def close(self):
        self.server.close()
        self._drop()

    def _accept(self):
        while self.server.hasPendingConnections():
            socket = self.server.nextPendingConnection()
            if self.socket is not None:
                socket.write(
                    encode(
                        failure("RATE_LIMITED", "FreeCAD is busy with another client.")
                    )
                )
                self._see_off(socket)
                continue
            self.socket, self.connection = socket, Connection()
            self.buffer, self.waiting = b"", 0
            socket.readyRead.connect(lambda s=socket: self._read(s))
            socket.disconnected.connect(lambda s=socket: self._gone(s))
            self.timer.start(self.hello_ms)
            if socket.bytesAvailable():
                self._read(socket)

    def _read(self, socket):
        if socket is not self.socket:
            return
        self.buffer += bytes(socket.readAll().data())
        while socket is self.socket:
            end = self.buffer.find(b"\n")
            if end < 0 and len(self.buffer) <= MAX_LINE_BYTES:
                return
            # Over the limit: hand the start on, so that the session refuses it like any bad message.
            cut = end if end >= 0 else len(self.buffer)
            line, self.buffer = self.buffer[:cut], self.buffer[cut + 1 :]
            self.waiting += 1
            self.timer.stop()
            self.session.handle(
                self.connection,
                line,
                lambda answer, close, s=socket: self._reply(s, answer, close),
            )

    def _reply(self, socket, answer, close):
        if socket is not self.socket:
            return  # the client left; the answer is kept for a repeated step
        self.waiting -= 1
        socket.write(encode(answer))
        socket.flush()
        if close:
            self._drop()
        elif self.waiting == 0:
            self.timer.start(
                self.idle_ms if self.connection.authenticated else self.hello_ms
            )

    def _idle(self):
        self._drop()

    def _drop(self):
        socket, self.socket, self.connection = self.socket, None, None
        self.buffer = b""
        self.timer.stop()
        if socket is not None:
            self._see_off(socket)

    def _see_off(self, socket):
        """Close a connection after what was written has arrived.

        Closing with unread input makes the system throw the last answer away, so input is read and dropped until
        the client closes, for a short time only.
        """
        socket.disconnected.connect(socket.deleteLater)
        if socket.state() != QtNetwork.QAbstractSocket.SocketState.ConnectedState:
            socket.deleteLater()
            return
        socket.readyRead.connect(lambda s=socket: s.readAll())
        socket.readAll()
        socket.flush()
        QtCore.QTimer.singleShot(LINGER_MS, socket, socket.disconnectFromHost)

    def _gone(self, socket):
        if socket is self.socket:
            self._drop()
