import socket

s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
s.settimeout(1.0)
result = s.connect_ex(('127.0.0.1', 8899))
s.close()
print("Port 8899 open:", result == 0)
