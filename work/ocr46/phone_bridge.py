"""Pair a phone browser on Wi-Fi to the local YanWrite service."""
from argparse import ArgumentParser
from http.client import HTTPConnection
from http.cookies import SimpleCookie, CookieError
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from ipaddress import ip_address,ip_network
from secrets import token_urlsafe, compare_digest
import socket
from urllib.parse import urlsplit

PRIVATE=[ip_network(cidr) for cidr in ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16')]
LANDING=b'''<!doctype html><meta name="viewport" content="width=device-width,initial-scale=1"><title>YanWrite</title>
<p id="status">Pairing with YanWrite on this Wi-Fi network...</p><script>
const secret=location.hash.slice(1); history.replaceState(null,"","/pair");
fetch("/pair",{method:"POST",body:secret,credentials:"same-origin"}).then(r=>{if(!r.ok)throw Error();location.replace("/")})
.catch(()=>document.getElementById("status").textContent="Open the full pairing link displayed on your computer.");</script>'''

def private(addr):
    return any(ip_address(addr) in net for net in PRIVATE)

class PhoneHandler(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def send_data(self,status,data=b'',media='text/plain; charset=utf-8',cookie=None):
        self.send_response(status)
        self.send_header('Content-Type',media)
        self.send_header('Content-Length',str(len(data)))
        self.send_header('Cache-Control','no-store')
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header('X-Content-Type-Options','nosniff')
        if cookie:
            self.send_header('Set-Cookie',cookie)
        self.end_headers()
        self.wfile.write(data)

    def send_stream(self, reply):
        self.send_response(reply.status)
        self.send_header('Content-Type', 'application/x-ndjson; charset=utf-8')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Connection', 'close')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.end_headers()
        self.close_connection = True
        try:
            while line := reply.readline():
                self.wfile.write(line)
                self.wfile.flush()
        except OSError:
            pass

    def dispatch(self):
        if self.headers.get('Host')!=self.server.authority or self.headers.get('Origin','http://'+self.server.authority)!='http://'+self.server.authority:
            return self.send_data(403)
        try:
            size=int(self.headers.get('Content-Length','0'))
        except ValueError:
            return self.send_data(400)
        if size<0 or size>16*1024*1024:
            return self.send_data(413)
        route=urlsplit(self.path).path
        if route=='/pair':
            if self.command=='GET':
                return self.send_data(200,LANDING,'text/html; charset=utf-8')
            if size>100 or not compare_digest(self.rfile.read(size),self.server.pairing.encode('ascii')):
                return self.send_data(403)
            return self.send_data(200,cookie=f'yanwrite_wifi={self.server.session}; HttpOnly; SameSite=Strict; Path=/')
        jar=SimpleCookie()
        try:
            jar.load(self.headers.get('Cookie',''))
        except CookieError:
            return self.send_data(403)
        value=jar.get('yanwrite_wifi')
        if not value or not compare_digest(value.value.encode('utf8'),self.server.session.encode('ascii')):
            return self.send_data(403)
        if (self.command,route) not in {('GET','/'),('GET','/index.html'),('GET','/health'),('GET','/favicon.ico'),('POST','/api/score-short'),('POST','/api/ocr'),('POST','/api/ocr-region')}:
            return self.send_data(404)
        conn=HTTPConnection('127.0.0.1',self.server.upstream,timeout=1200)
        try:
            headers={k:self.headers[k] for k in ['Content-Type','X-OCR-Mode','Accept'] if k in self.headers}
            data=self.rfile.read(size) if self.command=='POST' else None
            conn.request(self.command,route,body=data,headers=headers)
            reply=conn.getresponse()
            if reply.getheader('Content-Type', '').startswith('application/x-ndjson'):
                return self.send_stream(reply)
            self.send_data(reply.status,reply.read(),reply.getheader('Content-Type','application/octet-stream'))
        except OSError:
            return self.send_data(502,'请先在电脑上启动手写复核工作台。'.encode())
        finally:
            conn.close()
    do_GET=dispatch
    do_POST=dispatch

def gateway(host,port,upstream,*,test_loopback=False):
    addr=ip_address(host)
    if addr.version!=4 or not (private(host) or test_loopback and addr.is_loopback):
        raise ValueError('请选择本机 Wi-Fi 的私人 IPv4 地址。')
    app=ThreadingHTTPServer((host,port),PhoneHandler)
    app.authority=f'{host}:{app.server_port}'
    app.upstream=upstream
    app.session=token_urlsafe(32)
    app.pairing=token_urlsafe(24)
    return app

if __name__=='__main__':
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('--ip')
    parser.add_argument('--port',type=int,default=8231)
    parser.add_argument('--workbench-port',type=int,default=8238)
    args=parser.parse_args()
    candidates=list(dict.fromkeys(v[4][0] for v in socket.getaddrinfo(socket.gethostname(),None,socket.AF_INET) if private(v[4][0])))
    if args.ip:
        host=args.ip
    elif len(candidates)==1:
        host=candidates[0]
    else:
        parser.error('请用 --ip 指定 Wi-Fi 地址，可选 '+'、'.join(candidates))
    with gateway(host,args.port,args.workbench_port) as app:
        print('手机与电脑连接同一 Wi-Fi，用手机浏览器打开以下配对链接。关闭此窗口即停止共享。',flush=True)
        print('http://'+app.authority+'/pair#'+app.pairing,flush=True)
        app.serve_forever()
