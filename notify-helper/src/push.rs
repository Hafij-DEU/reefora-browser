// SPDX-License-Identifier: GPL-3.0-only
//! The connection to the push service (the one that Firefox uses).

use rustls::pki_types::ServerName;
use rustls::{ClientConfig, ClientConnection, RootCertStore, StreamOwned};
use serde_json::Value;
use std::io::{self, ErrorKind};
use std::net::{TcpStream, ToSocketAddrs};
use std::os::fd::{AsRawFd, RawFd};
use std::sync::Arc;
use std::time::Duration;
use tungstenite::{Error, Message, WebSocket};

const HOST: &str = "push.services.mozilla.com";
const TIMEOUT: Duration = Duration::from_secs(15);

pub struct Connection {
    socket: WebSocket<StreamOwned<ClientConnection, TcpStream>>,
    fd: RawFd,
}

fn other(e: impl std::error::Error + Send + Sync + 'static) -> io::Error {
    io::Error::other(e)
}

impl Connection {
    pub fn open() -> io::Result<Connection> {
        let mut last = io::Error::from(ErrorKind::NotFound);
        let mut stream = None;
        for address in (HOST, 443).to_socket_addrs()? {
            match TcpStream::connect_timeout(&address, TIMEOUT) {
                Ok(s) => {
                    stream = Some(s);
                    break;
                }
                Err(e) => last = e,
            }
        }
        let stream = stream.ok_or(last)?;
        stream.set_read_timeout(Some(TIMEOUT))?;
        stream.set_write_timeout(Some(TIMEOUT))?;
        let fd = stream.as_raw_fd();
        let roots = RootCertStore { roots: webpki_roots::TLS_SERVER_ROOTS.to_vec() };
        let config = ClientConfig::builder_with_provider(Arc::new(rustls::crypto::ring::default_provider()))
            .with_safe_default_protocol_versions()
            .map_err(other)?
            .with_root_certificates(roots)
            .with_no_client_auth();
        let name = ServerName::try_from(HOST).map_err(other)?;
        let tls = ClientConnection::new(Arc::new(config), name).map_err(other)?;
        let (socket, _) = tungstenite::client(format!("wss://{HOST}/"), StreamOwned::new(tls, stream))
            .map_err(|e| io::Error::other(e.to_string()))?;
        socket.get_ref().sock.set_nonblocking(true)?;
        Ok(Connection { socket, fd })
    }

    pub fn fd(&self) -> RawFd {
        self.fd
    }

    pub fn send(&mut self, message: &Value) -> io::Result<()> {
        self.send_text(message.to_string())
    }

    /// The service answers with the same.
    pub fn ping(&mut self) -> io::Result<()> {
        self.send_text("{}".into())
    }

    fn send_text(&mut self, text: String) -> io::Result<()> {
        match self.socket.send(Message::text(text)) {
            Ok(()) => Ok(()),
            // It is kept and sent with the next one, or when reading.
            Err(Error::Io(e)) if e.kind() == ErrorKind::WouldBlock => Ok(()),
            Err(e) => Err(io::Error::other(e.to_string())),
        }
    }

    /// The next message, or None when there is nothing yet.
    pub fn receive(&mut self) -> io::Result<Option<Value>> {
        loop {
            match self.socket.read() {
                Ok(Message::Text(t)) => return Ok(Some(serde_json::from_str(t.as_str())?)),
                Ok(Message::Close(_)) => return Err(ErrorKind::ConnectionReset.into()),
                Ok(_) => {}
                Err(Error::Io(e)) if e.kind() == ErrorKind::WouldBlock => return Ok(None),
                Err(e) => return Err(io::Error::other(e.to_string())),
            }
        }
    }
}
