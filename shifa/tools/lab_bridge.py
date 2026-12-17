#!/usr/bin/env python3
"""Shifa laboratory analyzer bridge.

Runs on a PC connected to the analyzer (network or serial cable) and forwards every message to
Shifa over HTTPS with the Lab Interface Token (Shifa Settings > External Connections). Shifa
writes the results into the sample's Lab Tests; the technician checks and submits them.
Python 3.8+ standard library only (pyserial for serial ports). It does not need Frappe.

Examples
--------
ASTM over TCP, the bridge listens and the analyzer connects (most common):
    python3 lab_bridge.py --mode astm --listen 0.0.0.0:5000 \
        --shifa https://hospital.example.iq --analyzer SYSMEX1 --token XXXX

The bridge connects to the analyzer instead:
    python3 lab_bridge.py --mode astm --connect 192.168.1.50:5000 ...

HL7 v2 over MLLP:
    python3 lab_bridge.py --mode hl7 --listen 0.0.0.0:5100 \
        --shifa https://hospital.example.iq --analyzer MINDRAY1 --token XXXX

ASTM over a serial port (pip install pyserial):
    python3 lab_bridge.py --mode astm --serial COM3 --baud 9600 \
        --shifa https://hospital.example.iq --analyzer SYSMEX1 --token XXXX

The token can also be given in the environment (SHIFA_LAB_TOKEN) so it is not seen in the process
list. Messages Shifa could not receive are kept in the spool folder and sent again when the bridge
starts and every few minutes.
"""

import argparse
import glob
import json
import logging
import os
import re
import socket
import socketserver
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

STX, ETX, ETB, EOT, ENQ, ACK, NAK = b"\x02", b"\x03", b"\x17", b"\x04", b"\x05", b"\x06", b"\x15"
VT, FS, CR = b"\x0b", b"\x1c", b"\x0d"
ENDPOINT = "/api/method/shifa.connect.lab_interface.receive_message"

_logger = logging.getLogger("lab_bridge")


class ShifaClient:
	def __init__(self, base_url, analyzer, token, spool="unsent", timeout=20):
		if not base_url.startswith("https://") and not base_url.startswith("http://localhost"):
			_logger.warning("Shifa is not reached over HTTPS: the token and the results travel unencrypted.")
		query = urllib.parse.urlencode({"analyzer": analyzer})
		self.url = "%s%s?%s" % (base_url.rstrip("/"), ENDPOINT, query)
		self.token = token
		self.spool = spool
		self.timeout = timeout
		self.lock = threading.Lock()

	def post(self, text):
		request = urllib.request.Request(
			self.url,
			data=text.encode("utf-8"),
			method="POST",
			headers={"Authorization": "Bearer %s" % self.token, "Content-Type": "text/plain; charset=utf-8"},
		)
		with urllib.request.urlopen(request, timeout=self.timeout) as response:
			return json.loads(response.read().decode("utf-8") or "{}")

	def send(self, text, retries=5):
		for attempt in range(1, retries + 1):
			try:
				result = self.post(text)
				_logger.info("Shifa: %s", {k: v for k, v in result.items() if k != "orders"})
				return result
			except urllib.error.HTTPError as error:
				if error.code in (400, 401, 403, 404):
					_logger.error("Shifa refused the message (%s). Check the token and the analyzer code.", error.code)
					break
				_logger.warning("Shifa error %s (attempt %s/%s)", error.code, attempt, retries)
			except (urllib.error.URLError, OSError, ValueError) as error:
				_logger.warning("Shifa not reachable (attempt %s/%s): %s", attempt, retries, error)
			time.sleep(min(30, 2**attempt))
		self.save(text)
		return {}

	def save(self, text):
		os.makedirs(self.spool, exist_ok=True)
		name = os.path.join(self.spool, "unsent_%s_%04d.txt" % (time.strftime("%Y%m%d_%H%M%S"), int(time.time() * 1000) % 10000))
		with open(name, "w", encoding="utf-8") as handle:
			handle.write(text)
		_logger.error("Message kept in %s, it will be sent again", name)

	def resend_spooled(self):
		with self.lock:
			for name in sorted(glob.glob(os.path.join(self.spool, "unsent_*.txt"))):
				with open(name, encoding="utf-8") as handle:
					text = handle.read()
				try:
					self.post(text)
				except (urllib.error.URLError, OSError, ValueError) as error:
					_logger.info("Spooled messages wait: %s", error)
					return
				os.remove(name)
				_logger.info("Sent %s", name)


def checksum(body):
	return b"%02X" % (sum(body) % 256)


def build_frames(message):
	"""ASTM E1381 framing for outgoing orders: 240 characters a frame, numbered 1-7 then 0."""
	raw = message.encode("latin-1", "replace")
	chunks = [raw[i : i + 240] for i in range(0, len(raw), 240)] or [b""]
	frames = []
	for index, chunk in enumerate(chunks):
		end = ETX if index == len(chunks) - 1 else ETB
		body = str((index + 1) % 8).encode() + chunk + end
		frames.append(STX + body + checksum(body) + CR + b"\n")
	return frames


class AstmSession:
	"""ASTM E1381 low-level protocol: receives frames (ACK when the checksum is right, NAK
	otherwise), forwards the message at EOT, and sends the host query answers back."""

	def __init__(self, read, write, client):
		self.read, self.write, self.client = read, write, client

	def run(self):
		buffer, frames = b"", []
		while True:
			byte = self.read(1)
			if not byte:
				return
			if byte == ENQ:
				frames = []
				self.write(ACK)
			elif byte == STX:
				buffer = STX
			elif byte == EOT:
				if frames:
					text = "".join(frames)
					result = self.client.send(text)
					for order in result.get("orders") or []:
						self.send_message(order)
				frames = []
			elif buffer:
				buffer += byte
				if buffer.endswith(b"\r\n") and (ETX in buffer or ETB in buffer):
					end = buffer.find(ETX) if ETX in buffer else buffer.find(ETB)
					body, received = buffer[1 : end + 1], buffer[end + 1 : end + 3]
					if checksum(body) == received.upper():
						frames.append(body[1:-1].decode("latin-1"))
						self.write(ACK)
					else:
						_logger.warning("Checksum error, NAK")
						self.write(NAK)
					buffer = b""

	def send_message(self, message):
		self.write(ENQ)
		if self.read(1) != ACK:
			_logger.warning("The analyzer did not accept the order")
			return
		for frame in build_frames(message):
			for _attempt in range(6):
				self.write(frame)
				if self.read(1) == ACK:
					break
		self.write(EOT)


class HL7Session:
	"""HL7 v2 over MLLP: <VT> message <FS><CR>, answered with Shifa's ACK (or a local one)."""

	def __init__(self, read, write, client):
		self.read, self.write, self.client = read, write, client

	def run(self):
		buffer = b""
		while True:
			chunk = self.read(4096)
			if not chunk:
				return
			buffer += chunk
			while VT in buffer and FS + CR in buffer:
				start, end = buffer.index(VT), buffer.index(FS + CR)
				message = buffer[start + 1 : end].decode("utf-8", "replace")
				buffer = buffer[end + 2 :]
				result = self.client.send(message)
				ack = result.get("ack") or self.local_ack(message)
				self.write(VT + ack.encode("utf-8") + FS + CR)

	@staticmethod
	def local_ack(message):
		msh = re.split(r"[\r\n]", message)[0].split("|")
		control = msh[9] if len(msh) > 9 else ""
		return "MSH|^~\\&|SHIFA_BRIDGE||||%s||ACK|%s|P|2.3\rMSA|AA|%s\r" % (time.strftime("%Y%m%d%H%M%S"), control, control)


def make_handler(mode, client):
	class Handler(socketserver.BaseRequestHandler):
		def handle(self):
			_logger.info("Analyzer connected from %s", self.client_address)
			sock = self.request
			session_cls = AstmSession if mode == "astm" else HL7Session
			session_cls(sock.recv, sock.sendall, client).run()
			_logger.info("Analyzer disconnected")

	return Handler


def resend_loop(client, every=300):
	while True:
		client.resend_spooled()
		time.sleep(every)


def main():
	parser = argparse.ArgumentParser(description="Shifa lab analyzer bridge")
	parser.add_argument("--mode", choices=["astm", "hl7"], required=True)
	parser.add_argument("--listen", help="host:port to listen on (TCP server mode)")
	parser.add_argument("--connect", help="host:port of the analyzer (TCP client mode)")
	parser.add_argument("--serial", help="serial port, e.g. COM3 or /dev/ttyUSB0")
	parser.add_argument("--baud", type=int, default=9600)
	parser.add_argument("--shifa", required=True, help="Shifa address, e.g. https://hospital.example.iq")
	parser.add_argument("--analyzer", required=True, help="Analyzer Code set in Shifa's Lab Analyzer")
	parser.add_argument("--token", default=os.environ.get("SHIFA_LAB_TOKEN"), help="Lab Interface Token (or SHIFA_LAB_TOKEN)")
	parser.add_argument("--spool", default="unsent", help="folder for messages Shifa could not receive")
	parser.add_argument("--verbose", action="store_true")
	args = parser.parse_args()
	if not args.token:
		parser.error("give --token or set SHIFA_LAB_TOKEN")
	logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
	client = ShifaClient(args.shifa, args.analyzer, args.token, spool=args.spool)
	threading.Thread(target=resend_loop, args=(client,), daemon=True).start()
	session_cls = AstmSession if args.mode == "astm" else HL7Session

	if args.serial:
		import serial  # pyserial

		port = serial.Serial(args.serial, args.baud, timeout=None)
		_logger.info("Listening on %s at %s baud", args.serial, args.baud)
		session_cls(port.read, port.write, client).run()
	elif args.connect:
		host, port = args.connect.rsplit(":", 1)
		while True:
			try:
				with socket.create_connection((host, int(port))) as sock:
					_logger.info("Connected to the analyzer at %s", args.connect)
					session_cls(sock.recv, sock.sendall, client).run()
			except OSError as error:
				_logger.warning("Connection error: %s", error)
			time.sleep(5)
	else:
		host, port = (args.listen or "0.0.0.0:5000").rsplit(":", 1)
		server = socketserver.ThreadingTCPServer((host, int(port)), make_handler(args.mode, client))
		server.daemon_threads = True
		_logger.info("Waiting for the analyzer on %s:%s (%s)", host, port, args.mode.upper())
		server.serve_forever()


if __name__ == "__main__":
	main()
